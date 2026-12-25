"""ORM tables. Money columns are integers (minor units / scaled rates); never Float or Numeric."""

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from njord.dates import utc_now


class Base(DeclarativeBase):
    pass


class HouseholdMember(Base):
    __tablename__ = "household_member"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)


class User(Base):
    __tablename__ = "user_account"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(100), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    member_id: Mapped[int] = mapped_column(ForeignKey("household_member.id", ondelete="RESTRICT"))


class SessionToken(Base):
    __tablename__ = "session_token"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user_account.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class Institution(Base):
    __tablename__ = "institution"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)


class Account(Base):
    __tablename__ = "account"
    __table_args__ = (UniqueConstraint("institution_id", "name"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institution.id", ondelete="RESTRICT"))
    name: Mapped[str] = mapped_column(String(120))
    type: Mapped[str] = mapped_column(String(30))
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(String(10), default="active")
    liquidity: Mapped[str | None] = mapped_column(String(10), nullable=True)
    opened_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    closed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")
    # The bank's own identifier of the account ("sort-code number") seen in the first file
    # imported; later files naming a different one are refused.
    source_ref: Mapped[str | None] = mapped_column(String(40), nullable=True)


class AccountOwner(Base):
    __tablename__ = "account_owner"
    __table_args__ = (CheckConstraint("share_bp > 0 AND share_bp <= 10000", name="share_range"),)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("account.id", ondelete="CASCADE"), primary_key=True
    )
    member_id: Mapped[int] = mapped_column(
        ForeignKey("household_member.id", ondelete="RESTRICT"), primary_key=True
    )
    share_bp: Mapped[int] = mapped_column(Integer)


class ImportBatch(Base):
    __tablename__ = "import_batch"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    file_sha256: Mapped[str] = mapped_column(String(64), unique=True)
    parser: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20), default="committed")
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    actor_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # The account the file was imported into (a file of several accounts leaves it empty), the
    # name the file had, and when the import was undone: the batch outlives its rows for that.
    account_id: Mapped[int | None] = mapped_column(ForeignKey("account.id"), nullable=True)
    file_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    undone_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # The bank reference this import gave its account (its first file naming one), and the one
    # its file named. Undoing an import that gave the reference takes it back once no standing
    # import of the account names it, so a file put in the wrong account can go to the right one.
    ref_set: Mapped[str | None] = mapped_column(String(100), nullable=True)
    file_ref: Mapped[str | None] = mapped_column(String(100), nullable=True)


class BalanceSnapshot(Base):
    __tablename__ = "balance_snapshot"
    __table_args__ = (
        UniqueConstraint("account_id", "as_of", "source"),
        Index("ix_snapshot_account_date", "account_id", "as_of"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("account.id", ondelete="RESTRICT"))
    as_of: Mapped[date] = mapped_column(Date)
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    source: Mapped[str] = mapped_column(String(30))
    import_batch_id: Mapped[int | None] = mapped_column(
        ForeignKey("import_batch.id", ondelete="RESTRICT"), nullable=True
    )


class FxRate(Base):
    __tablename__ = "fx_rate"
    __table_args__ = (
        UniqueConstraint("as_of", "base", "quote", "source"),
        CheckConstraint("rate_scaled > 0", name="rate_positive"),
        Index("ix_fx_pair_date", "base", "quote", "as_of"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    as_of: Mapped[date] = mapped_column(Date)
    base: Mapped[str] = mapped_column(String(3))
    quote: Mapped[str] = mapped_column(String(3))
    rate_scaled: Mapped[int] = mapped_column(BigInteger)
    source: Mapped[str] = mapped_column(String(30))


class AuditEvent(Base):
    __tablename__ = "audit_event"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    actor_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[str] = mapped_column(String(120), default="")
    detail_json: Mapped[str] = mapped_column(Text, default="{}")


class AppMeta(Base):
    __tablename__ = "app_meta"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(String(255))


class Mortgage(Base):
    """Settings of a mortgage account. The balance itself comes from the entered snapshots."""

    __tablename__ = "mortgage"
    __table_args__ = (
        CheckConstraint("payment_day >= 1 AND payment_day <= 28", name="payment_day_range"),
        CheckConstraint("basis IN ('daily', 'monthly', 'month_end')", name="basis_values"),
    )
    account_id: Mapped[int] = mapped_column(
        ForeignKey("account.id", ondelete="CASCADE"), primary_key=True
    )
    payment_day: Mapped[int] = mapped_column(Integer, default=1)
    basis: Mapped[str] = mapped_column(String(10), default="daily")


class MortgageTerm(Base):
    __tablename__ = "mortgage_term"
    __table_args__ = (
        UniqueConstraint("account_id", "effective_from"),
        CheckConstraint("annual_rate_ppm >= 0", name="rate_not_negative"),
        CheckConstraint("payment_minor >= 0", name="payment_not_negative"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("mortgage.account_id", ondelete="CASCADE"))
    effective_from: Mapped[date] = mapped_column(Date)
    annual_rate_ppm: Mapped[int] = mapped_column(Integer)
    payment_minor: Mapped[int] = mapped_column(BigInteger)


class SavingsTerm(Base):
    """An AER rate that applies to a savings or cash ISA account from a date (a fixed rate has
    an end date; the rate that follows is a later term)."""

    __tablename__ = "savings_term"
    __table_args__ = (
        UniqueConstraint("account_id", "effective_from"),
        CheckConstraint("aer_ppm >= 0 AND aer_ppm <= 1000000", name="aer_range"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("account.id", ondelete="CASCADE"))
    effective_from: Mapped[date] = mapped_column(Date)
    aer_ppm: Mapped[int] = mapped_column(Integer)
    fixed_until: Mapped[date | None] = mapped_column(Date, nullable=True)


class PlannerBuffer(Base):
    """The least a current account should hold, as the cash plan sees it."""

    __tablename__ = "planner_buffer"
    __table_args__ = (CheckConstraint("buffer_minor >= 0", name="buffer_not_negative"),)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("account.id", ondelete="CASCADE"), primary_key=True
    )
    buffer_minor: Mapped[int] = mapped_column(BigInteger)


class SecurityPrice(Base):
    """The closing price of a listed security on a day, in millionths of its currency unit."""

    __tablename__ = "security_price"
    __table_args__ = (
        UniqueConstraint("ticker", "as_of"),
        Index("ix_price_ticker_date", "ticker", "as_of"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticker: Mapped[str] = mapped_column(String(20))
    as_of: Mapped[date] = mapped_column(Date)
    close_scaled: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))


class Position(Base):
    """A lot: on this date shares of a listed security were added (bought or vested, positive)
    or sold (negative), at an optional price per share in millionths of the quote currency."""

    __tablename__ = "position"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("account.id", ondelete="CASCADE"))
    ticker: Mapped[str] = mapped_column(String(20))
    kind: Mapped[str] = mapped_column(
        String(12), default="open_market", server_default="open_market"
    )  # or "rsu"
    as_of: Mapped[date] = mapped_column(Date)
    shares_micro: Mapped[int] = mapped_column(BigInteger)
    price_scaled: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    # RSUs only: when the package was granted and the share price then
    grant_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    grant_price_scaled: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class CategoryRule(Base):
    """The owner's category for everything paid to, or received from, one payee."""

    __tablename__ = "category_rule"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    payee_key: Mapped[str] = mapped_column(String(120), unique=True)
    category: Mapped[str] = mapped_column(String(80))


class PlannerItem(Base):
    """The owner's correction of a detected item: ignore it, rename it, change amount or day."""

    __tablename__ = "planner_item"
    __table_args__ = (
        UniqueConstraint("account_id", "key"),
        CheckConstraint("day IS NULL OR (day >= 1 AND day <= 31)", name="planner_day_range"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("account.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(120))
    ignored: Mapped[bool] = mapped_column(default=False)
    amount_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    label: Mapped[str | None] = mapped_column(String(80), nullable=True)  # the owner's name


class MortgageOverpayment(Base):
    __tablename__ = "mortgage_overpayment"
    __table_args__ = (CheckConstraint("amount_minor > 0", name="overpayment_positive"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("mortgage.account_id", ondelete="CASCADE"))
    on_date: Mapped[date] = mapped_column(Date)
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    note: Mapped[str] = mapped_column(String(200), default="")


class ScheduledFlow(Base):
    """A recurring amount in or out. `account_id` is null for money that appears in no account."""

    __tablename__ = "scheduled_flow"
    __table_args__ = (
        CheckConstraint("amount_minor > 0", name="flow_amount_positive"),
        CheckConstraint("direction IN ('in', 'out')", name="flow_direction"),
        CheckConstraint("frequency IN ('monthly', 'quarterly', 'annual')", name="flow_frequency"),
        CheckConstraint("day >= 1 AND day <= 28", name="flow_day_range"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    direction: Mapped[str] = mapped_column(String(3))
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3), default="GBP")
    frequency: Mapped[str] = mapped_column(String(10), default="monthly")
    day: Mapped[int] = mapped_column(Integer, default=1)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    account_id: Mapped[int | None] = mapped_column(
        ForeignKey("account.id", ondelete="RESTRICT"), nullable=True
    )


class FlowOwner(Base):
    __tablename__ = "flow_owner"
    __table_args__ = (CheckConstraint("share_bp > 0 AND share_bp <= 10000", name="flow_share"),)
    flow_id: Mapped[int] = mapped_column(
        ForeignKey("scheduled_flow.id", ondelete="CASCADE"), primary_key=True
    )
    member_id: Mapped[int] = mapped_column(
        ForeignKey("household_member.id", ondelete="RESTRICT"), primary_key=True
    )
    share_bp: Mapped[int] = mapped_column(Integer)


class FlowEntry(Base):
    """What actually arrived (or left) for a flow in a month; replaces the plan in history."""

    __tablename__ = "flow_entry"
    __table_args__ = (UniqueConstraint("flow_id", "period"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    flow_id: Mapped[int] = mapped_column(ForeignKey("scheduled_flow.id", ondelete="CASCADE"))
    period: Mapped[str] = mapped_column(String(7))  # YYYY-MM
    amount_minor: Mapped[int] = mapped_column(BigInteger)


class ForecastAssumption(Base):
    __tablename__ = "forecast_assumption"
    account_id: Mapped[int] = mapped_column(
        ForeignKey("account.id", ondelete="CASCADE"), primary_key=True
    )
    annual_growth_ppm: Mapped[int] = mapped_column(Integer, default=0)


class SavingsGoal(Base):
    __tablename__ = "savings_goal"
    __table_args__ = (CheckConstraint("target_minor > 0", name="goal_target_positive"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    target_minor: Mapped[int] = mapped_column(BigInteger)
    target_date: Mapped[date] = mapped_column(Date)
    account_id: Mapped[int | None] = mapped_column(
        ForeignKey("account.id", ondelete="SET NULL"), nullable=True
    )
    current_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    # The currency the goal was made in; it is weighed in the general currency at today's rate.
    currency: Mapped[str] = mapped_column(String(3), default="GBP", server_default="GBP")


class BankTransaction(Base):
    __tablename__ = "bank_transaction"
    __table_args__ = (
        UniqueConstraint("account_id", "row_key"),
        Index("ix_tx_account_date", "account_id", "posted_on"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("account.id", ondelete="RESTRICT"))
    posted_on: Mapped[date] = mapped_column(Date)
    amount_minor: Mapped[int] = mapped_column(BigInteger)  # money out is negative
    currency: Mapped[str] = mapped_column(String(3))
    description: Mapped[str] = mapped_column(String(300), default="")
    category: Mapped[str | None] = mapped_column(String(80), nullable=True)
    # True when a category rule gave the category, so changing the rule can move it; a category
    # the owner or the bank chose is never touched by a rule.
    rule_applied: Mapped[bool] = mapped_column(default=False, server_default=false())
    excluded: Mapped[bool] = mapped_column(default=False)
    row_key: Mapped[str] = mapped_column(String(64))
    import_batch_id: Mapped[int | None] = mapped_column(
        ForeignKey("import_batch.id", ondelete="RESTRICT"), nullable=True
    )


class MonthClose(Base):
    """A month the household has closed: the owner went through its statements and balances.
    Closing records the fact; it locks nothing."""

    __tablename__ = "month_close"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    month: Mapped[str] = mapped_column(String(7), unique=True)  # YYYY-MM
    closed_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    closed_by: Mapped[int | None] = mapped_column(Integer, nullable=True)  # the user who closed it


class ImportFormat(Base):
    """How one bank's CSV is read: its header and which column means what. Confirmed once by a
    person, then applied to every later file with the same header. Holds no statement data."""

    __tablename__ = "import_format"
    __table_args__ = (
        UniqueConstraint("bank", "header_key"),
        Index("ix_import_format_header_key", "header_key"),
        # Import batches name the format that read them by id ("tx_format:<id>/1"), so a deleted
        # format's id is never given to another bank's.
        {"sqlite_autoincrement": True},
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bank: Mapped[str] = mapped_column(String(120))
    header_key: Mapped[str] = mapped_column(String(64))
    header: Mapped[str] = mapped_column(Text)  # JSON: the header cells as written
    mapping: Mapped[str] = mapped_column(Text)  # JSON: a validated `Mapping`
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
