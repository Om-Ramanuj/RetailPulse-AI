import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ThemeProvider } from './context/ThemeContext';
import { AppLayout } from './components/layout/AppLayout';
import { AlertBanner, LoadingState } from './components/common/UI';
import { LoginPage } from './pages/LoginPage';
import { OverviewPage } from './pages/OverviewPage';
import { ProductIntelligencePage } from './pages/ProductIntelligencePage';
import { CalendarIntelligencePage } from './pages/CalendarIntelligencePage';
import { ForecastCentrePage } from './pages/ForecastCentrePage';
import { EmployeePlanningPage } from './pages/EmployeePlanningPage';
import { ProfitIntelligencePage } from './pages/ProfitIntelligencePage';
import { DataManagementPage } from './pages/DataManagementPage';
import { SettingsPage } from './pages/SettingsPage';
import type { UserRole } from './types';

const RoleGuard: React.FC<{ roles: UserRole[]; children: React.ReactNode }> = ({ roles, children }) => {
  const { user } = useAuth();
  if (!user || !roles.includes(user.role)) {
    return (
      <AlertBanner variant="error" title="Access Restricted">
        Your role ({user?.role || 'unknown'}) does not have permission to view this page. Backend API access is likewise enforced.
      </AlertBanner>
    );
  }
  return <>{children}</>;
};

const AppRoutes: React.FC = () => {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50 dark:bg-slate-950">
        <LoadingState message="Starting RetailPulse AI..." />
      </div>
    );
  }
  if (!user) return <LoginPage />;

  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route path="/" element={<OverviewPage />} />
        <Route path="/products" element={<ProductIntelligencePage />} />
        <Route path="/calendar" element={<CalendarIntelligencePage />} />
        <Route path="/forecasts" element={<ForecastCentrePage />} />
        <Route
          path="/planning"
          element={
            <RoleGuard roles={['OWNER', 'MANAGER']}>
              <EmployeePlanningPage />
            </RoleGuard>
          }
        />
        <Route
          path="/profit"
          element={
            <RoleGuard roles={['OWNER', 'FINANCE']}>
              <ProfitIntelligencePage />
            </RoleGuard>
          }
        />
        <Route path="/data" element={<DataManagementPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
};

export const App: React.FC = () => (
  <ThemeProvider>
    <AuthProvider>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </AuthProvider>
  </ThemeProvider>
);

export default App;
