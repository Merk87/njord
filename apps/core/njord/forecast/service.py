"""Household forecast and savings goals built from balances, assumptions, flows and mortgages.

Contribution-based: only what is listed is projected. Salary and everyday spending are not
modelled, and mortgage payments are assumed funded from outside the listed accounts.
"""

from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.accounts.service import AccountError
from njord.dates import last_day
from njord.flows.service import all_flows, occurrences
from njord.forecast.engine import extra_needed, simulate
from njord.ledger.snapshots import NotFound, fx_rate_as_of
from njord.models import Account, ForecastAssumption, SavingsGoal, SavingsTerm
from njord.money import PPM, convert, div_half_even, format_ppm
from njord.mortgage.engine import balance_on
from njord.mortgage.service import build_view
from njord.reporting.overview import AccountRow, build_overview
from njord.savings.engine import SCALE, RateTerm, forecast_rates, simulate_rates, term_at

MAX_MONTHS = 480


def future_months(today: date, count: int) -> list[date]:
    out = []
    for k in range(1, count + 1):
        index = today.year * 12 + today.month - 1 + k
        out.append(last_day(index // 12, index % 12 + 1))
    return out


@dataclass
class Plan:
    today: date
    months: list[date]
    rows: dict[int, AccountRow]
    growth: dict[int, int]
    contributions: dict[int | None, list[int]]  # account id (None = no account) -> per month
    warnings: list[str] = field(default_factory=list)
    terms: dict[int, list[RateTerm]] = field(default_factory=dict)  # fixed-rate savings


def _plan(s: Session, today: date, count: int, reporting_currency: str) -> Plan:
    overview = build_overview(
        s,
        view="household",
        start=today - timedelta(days=31),
        end=today,
        reporting_currency=reporting_currency,
    )
    rows = {r.account_id: r for r in overview.accounts}
    growth = {a.account_id: a.annual_growth_ppm for a in s.scalars(select(ForecastAssumption))}
    months = future_months(today, count)
    periods = [f"{d.year:04d}-{d.month:02d}" for d in months]
    contributions: dict[int | None, list[int]] = {}
    warnings: list[str] = []
    current = f"{today.year:04d}-{today.month:02d}"
    for flow in all_flows(s):
        amount = flow.amount_minor
        if flow.currency != reporting_currency:
            # A projection: a flow in another currency counts at today's rate.
            rate = fx_rate_as_of(s, flow.currency, reporting_currency, today)
            if rate is None:
                warnings.append(
                    f"'{flow.name}' is in {flow.currency} and there is no "
                    f"{flow.currency}/{reporting_currency} rate yet; it is not in the forecast"
                )
                continue
            amount = convert(amount, flow.currency, reporting_currency, rate.rate_scaled)
        if flow.account_id is not None and flow.account_id not in rows:
            warnings.append(
                f"'{flow.name}' goes into an account that is closed or has no balance; "
                "it is not in the forecast"
            )
            continue
        sign = 1 if flow.direction == "in" else -1
        series = contributions.setdefault(flow.account_id, [0] * count)
        for period, on in occurrences(flow, current, periods[-1]):
            if period == current:
                if on > today:  # still to come this month: counted in the first projected month
                    series[0] += sign * amount
            else:
                series[periods.index(period)] += sign * amount
    for row in rows.values():
        if row.gbp_balance is None:
            warnings.append(f"{row.name} has no usable balance or exchange rate and counts as zero")
    terms: dict[int, list[RateTerm]] = {}
    for t in s.scalars(select(SavingsTerm).order_by(SavingsTerm.effective_from)):
        if t.account_id in rows and rows[t.account_id].kind == "asset":
            terms.setdefault(t.account_id, []).append(
                RateTerm(t.effective_from, t.aer_ppm, t.fixed_until)
            )
    for account_id, account_terms in terms.items():
        last = account_terms[-1]
        if last.fixed_until is not None and last.fixed_until < months[-1]:
            warnings.append(
                f"{rows[account_id].name}: the fixed rate ends on {last.fixed_until.isoformat()} "
                "and no rate follows it, so the forecast keeps the last rate. Add the rate "
                "that follows."
            )
    return Plan(today, months, rows, growth, contributions, warnings, terms)


def _fallback_rate(growth_ppm: int) -> int:
    """A plain yearly growth assumption as a monthly rate at the savings engine's scale."""
    return div_half_even(growth_ppm * (SCALE // PPM), 12)


def _shown_growth(plan: Plan, account_id: int) -> str:
    """The yearly rate to show: the fixed-rate term in force today, else the plain assumption."""
    term = term_at(plan.terms.get(account_id, []), plan.today)
    return format_ppm(term.aer_ppm if term else plan.growth.get(account_id, 0))


GROWTH_RANGE_PPM = 10_000  # the range band: every growth rate one percentage point either way
MIN_GROWTH_PPM = -PPM  # a plain growth assumption never goes below -100% a year


def _asset_paths(plan: Plan, count: int, shift_ppm: int = 0) -> dict[int, list[int]]:
    """Each asset's projected balance, with every growth rate moved by `shift_ppm`: the plain
    assumptions (never below -100%) and fixed savings rates (never below 0%)."""
    paths: dict[int, list[int]] = {}
    for row in plan.rows.values():
        if row.kind != "asset":
            continue
        start = row.gbp_balance or 0
        growth = max(plan.growth.get(row.account_id, 0) + shift_ppm, MIN_GROWTH_PPM)
        contributions = plan.contributions.get(row.account_id, [0] * count)
        if row.account_id in plan.terms:
            terms = [
                replace(t, aer_ppm=max(t.aer_ppm + shift_ppm, 0))
                for t in plan.terms[row.account_id]
            ]
            rates = forecast_rates(terms, plan.months, _fallback_rate(growth))
            paths[row.account_id] = simulate_rates(start, rates, contributions)
        else:
            paths[row.account_id] = simulate(start, growth, contributions)
    return paths


def build_forecast(s: Session, today: date, count: int, reporting_currency: str = "GBP") -> dict:
    plan = _plan(s, today, count, reporting_currency)
    liability_paths: dict[int, list[int]] = {}
    mortgages: list[dict] = []
    for row in plan.rows.values():
        start = row.gbp_balance or 0
        if row.kind == "asset":
            continue
        if row.type == "mortgage" and row.currency == reporting_currency:
            view = build_view(s, row.account_id, today)
            if view.config and view.anchor and view.terms:
                from njord.mortgage.engine import Overpayment, Term

                terms = [
                    Term(t.effective_from, t.annual_rate_ppm, t.payment_minor) for t in view.terms
                ]
                over = [Overpayment(o.on_date, o.amount_minor) for o in view.overpayments]
                liability_paths[row.account_id] = [
                    balance_on(
                        view.anchor[0],
                        view.anchor[1],
                        view.config.payment_day,
                        terms,
                        over,
                        d,
                        view.config.basis,
                    )
                    for d in plan.months
                ]
                mortgages.append(
                    {
                        "account_id": row.account_id,
                        "name": row.name,
                        "repaid_on": view.projection.repaid_on if view.projection else None,
                    }
                )
                continue
            plan.warnings.append(f"{row.name} has no rate or payment entered, so it stays flat")
            liability_paths[row.account_id] = [start] * count
        else:
            liability_paths[row.account_id] = [start] * count
    unallocated = simulate(0, 0, plan.contributions.get(None, [0] * count))
    start_assets = sum(r.gbp_balance or 0 for r in plan.rows.values() if r.kind == "asset")
    start_liab = sum(r.gbp_balance or 0 for r in plan.rows.values() if r.kind == "liability")

    def series(asset_paths: dict[int, list[int]]) -> list[dict]:
        points = [
            {
                "date": today,
                "assets": start_assets,
                "liabilities": start_liab,
                "net_worth": start_assets - start_liab,
            }
        ]
        for i, d in enumerate(plan.months):
            assets = sum(p[i] for p in asset_paths.values()) + unallocated[i]
            liabilities = sum(p[i] for p in liability_paths.values())
            points.append(
                {
                    "date": d,
                    "assets": assets,
                    "liabilities": liabilities,
                    "net_worth": assets - liabilities,
                }
            )
        return points

    assumptions = [
        {
            "account_id": r.account_id,
            "name": r.name,
            "growth": _shown_growth(plan, r.account_id),
            "from_terms": r.account_id in plan.terms,
        }
        for r in plan.rows.values()
        if r.kind == "asset"
    ]
    return {
        "is_projection": True,
        "reporting_currency": reporting_currency,
        "months": count,
        "series": series(_asset_paths(plan, count)),
        # The same projection with every growth rate one point lower and one point higher.
        "low": series(_asset_paths(plan, count, -GROWTH_RANGE_PPM)),
        "high": series(_asset_paths(plan, count, GROWTH_RANGE_PPM)),
        "unallocated_minor": unallocated[-1] if unallocated else 0,
        "assumptions": assumptions,
        "mortgages": mortgages,
        "warnings": plan.warnings,
        "notes": [
            "A projection, not a balance. It includes only the balances, growth assumptions, "
            "scheduled flows and mortgage schedules listed here.",
            "Salary and everyday spending are not modelled; mortgage payments are assumed to be "
            "paid from outside the listed accounts. Returns are nominal; inflation is ignored.",
        ],
    }


def growth_rows(s: Session, today: date, reporting_currency: str = "GBP") -> list[dict]:
    plan = _plan(s, today, 1, reporting_currency)
    return [
        {
            "account_id": r.account_id,
            "name": r.name,
            "type": r.type,
            "growth": _shown_growth(plan, r.account_id),
            "from_terms": r.account_id in plan.terms,
        }
        for r in plan.rows.values()
        if r.kind == "asset"
    ]


def set_growth(s: Session, account_id: int, ppm: int) -> None:
    account = s.get(Account, account_id)
    if account is None:
        raise NotFound("no such account")
    if not -1_000_000 <= ppm <= 1_000_000:
        raise AccountError("growth must be between -100% and 100% a year")
    row = s.get(ForecastAssumption, account_id)
    if row is None:
        s.add(ForecastAssumption(account_id=account_id, annual_growth_ppm=ppm))
    else:
        row.annual_growth_ppm = ppm
    s.flush()


def create_goal(
    s: Session,
    today: date,
    name: str,
    target_minor: int,
    target_date: date,
    account_id: int | None,
    current_minor: int,
    currency: str = "GBP",
) -> SavingsGoal:
    if not name.strip():
        raise AccountError("a goal needs a name")
    if target_minor <= 0:
        raise AccountError("the target must be greater than zero")
    if target_date <= today:
        raise AccountError("the target date must be in the future")
    if (target_date.year - today.year) * 12 + target_date.month - today.month > MAX_MONTHS:
        raise AccountError("the target date must be within 40 years")
    if account_id is not None and s.get(Account, account_id) is None:
        raise AccountError("unknown account")
    if current_minor < 0:
        raise AccountError("the current amount cannot be negative")
    goal = SavingsGoal(
        name=name.strip(),
        target_minor=target_minor,
        target_date=target_date,
        account_id=account_id,
        current_minor=current_minor,
        currency=currency,
    )
    s.add(goal)
    s.flush()
    return goal


def delete_goal(s: Session, goal_id: int) -> None:
    goal = s.get(SavingsGoal, goal_id)
    if goal is None:
        raise NotFound("no such goal")
    s.delete(goal)
    s.flush()


def goal_statuses(s: Session, today: date, reporting_currency: str = "GBP") -> list[dict]:
    goals = list(s.scalars(select(SavingsGoal).order_by(SavingsGoal.target_date, SavingsGoal.id)))
    if not goals:
        return []
    furthest = max(
        (g.target_date.year - today.year) * 12 + g.target_date.month - today.month for g in goals
    )
    plan = _plan(s, today, min(max(furthest, 1), MAX_MONTHS), reporting_currency)
    out = []
    for g in goals:
        months = max((g.target_date.year - today.year) * 12 + g.target_date.month - today.month, 1)
        months = min(months, MAX_MONTHS)
        own = {
            "id": g.id,
            "name": g.name,
            "goal_currency": g.currency,
            "goal_target_minor": g.target_minor,
            "target_date": g.target_date,
            "currency": reporting_currency,
        }
        # A goal made in another currency is weighed in the general one at today's rate.
        target, typed = g.target_minor, g.current_minor
        if g.currency != reporting_currency:
            rate = fx_rate_as_of(s, g.currency, reporting_currency, today)
            if rate is None:
                out.append(
                    {
                        **own,
                        "account_id": g.account_id,
                        "account_name": None,
                        "rate_missing": True,
                        "target_minor": None,
                        "current_minor": None,
                        "months": months,
                        "projected_minor": None,
                        "shortfall_minor": None,
                        "extra_monthly_minor": None,
                        "required_monthly_minor": None,
                        "on_track": None,
                        "is_projection": True,
                    }
                )
                continue
            target = convert(target, g.currency, reporting_currency, rate.rate_scaled)
            typed = convert(typed, g.currency, reporting_currency, rate.rate_scaled)
        row = plan.rows.get(g.account_id) if g.account_id is not None else None
        current = (row.gbp_balance or 0) if row is not None else typed
        growth = plan.growth.get(g.account_id, 0) if row is not None else 0
        base = (
            plan.contributions.get(g.account_id, [0] * months)[:months]
            if row is not None
            else [0] * months
        )
        path = simulate(current, growth, base)
        projected = path[-1] if path else current
        extra = extra_needed(current, target, growth, base)
        required = extra_needed(current, target, growth, [0] * months)
        out.append(
            {
                **own,
                "rate_missing": False,
                "target_minor": target,
                "account_id": g.account_id,
                "account_name": row.name if row else None,
                "current_minor": current,
                "months": months,
                "projected_minor": projected,
                "shortfall_minor": max(target - projected, 0),
                "extra_monthly_minor": extra,
                "required_monthly_minor": required,
                "on_track": projected >= target,
                "is_projection": True,
            }
        )
    return out
