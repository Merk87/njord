import { Navigate, Route, Routes, useNavigate } from 'react-router'
import { useAuth } from './auth'
import { AppShell } from './components/shell/AppShell'
import { HouseholdProvider } from './lib/household'
import AccountDetail from './pages/account/AccountDetail'
import { MortgagesRedirect } from './pages/account/redirects'
import MarketsPage from './pages/markets/MarketsPage'
import Accounts from './pages/accounts/Accounts'
import CashPlan from './pages/cashplan/CashPlan'
import MoneyFlow from './pages/flow/MoneyFlow'
import CloseMonth from './pages/inbox/CloseMonth'
import More from './pages/More'
import Overview from './pages/overview/Overview'
import PlanPage from './pages/plan/PlanPage'
import SettingsPage from './pages/settings/SettingsPage'
import TransactionsPage from './pages/transactions/TransactionsPage'
import SignedOut from './pages/setup/SignedOut'
import StartPage from './pages/start/StartPage'

// Every screen has an address. The addresses of the pages the redesign replaced redirect to the
// screen that took their place, so old bookmarks still land somewhere sensible.
export default function App() {
  const { state, signedIn } = useAuth()
  const navigate = useNavigate()
  if (state.status === 'loading') {
    return <p className="grid min-h-screen place-items-center bg-page text-muted">Loading…</p>
  }
  if (state.status === 'anon') {
    // Setup can name where to go next (Phones and other devices, when phones were chosen).
    return (
      <SignedOut
        onSignedIn={(user, next) => {
          signedIn(user)
          if (next) navigate(next)
        }}
      />
    )
  }

  return (
    <HouseholdProvider>
      <AppShell>
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/flow" element={<MoneyFlow />} />
          <Route path="/start" element={<StartPage />} />
          <Route path="/inbox" element={<CloseMonth />} />
          <Route path="/accounts" element={<Accounts />} />
          <Route path="/accounts/:id" element={<AccountDetail />} />
          <Route path="/transactions" element={<TransactionsPage />} />
          <Route path="/transactions/spending" element={<TransactionsPage />} />
          <Route path="/markets" element={<MarketsPage />} />
          <Route path="/cash-plan" element={<CashPlan />} />
          <Route path="/plan" element={<PlanPage />} />
          <Route path="/settings/:section?" element={<SettingsPage />} />
          <Route path="/more" element={<More />} />
          <Route path="/login" element={<Navigate to="/" replace />} />
          {/* Old addresses */}
          <Route path="/cashplan" element={<Navigate to="/cash-plan" replace />} />
          <Route path="/checkin" element={<Navigate to="/inbox?step=3" replace />} />
          <Route path="/imports" element={<Navigate to="/inbox?step=1" replace />} />
          <Route path="/snapshots" element={<Navigate to="/accounts" replace />} />
          <Route path="/mortgages" element={<MortgagesRedirect />} />
          <Route path="/savings" element={<Navigate to="/accounts?by=group" replace />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AppShell>
    </HouseholdProvider>
  )
}
