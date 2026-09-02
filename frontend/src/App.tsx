import { Navigate, Route, Routes } from"react-router-dom";
import { Layout } from"./components/Layout";
import { LoginForm } from"./components/LoginForm";
import { FullScreenLoader } from"./components/ui/spinner";
import { useAuth } from"./lib/auth";
import { MaintenancePlanner } from"./pages/MaintenancePlanner";
import { NetworkOverview } from"./pages/NetworkOverview";
import { TrafficView } from"./pages/TrafficView";
import { OptimizationResults } from"./pages/OptimizationResults";
import { ApprovalView } from"./pages/ApprovalView";
import { WhatIf } from"./pages/WhatIf";
export default function App() {
 const { user, status } = useAuth();

 if (status ==="loading") return <FullScreenLoader label="Restoring session…"/>;
 if (!user) return <LoginForm />;

 return (
  <Layout>
   <Routes>
    <Route path="/"element={<Navigate to="/optimization"replace />} />
    <Route path="/planner"element={<MaintenancePlanner />} />
    <Route path="/network"element={<NetworkOverview />} />
    <Route path="/traffic"element={<TrafficView />} />
    <Route path="/optimization"element={<OptimizationResults />} />
    <Route path="/what-if"element={<WhatIf />} />
    <Route path="/approvals"element={<ApprovalView />} />
    <Route path="*"element={<Navigate to="/optimization"replace />} />
   </Routes>
  </Layout>
 );
}
