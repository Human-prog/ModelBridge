import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import {
  createRootRoute,
  createRoute,
  createRouter,
  RouterProvider,
  Outlet,
} from '@tanstack/react-router';
import { DashboardLayout } from '@/components/layout/DashboardLayout';
import { OverviewPage } from '@/pages/OverviewPage';
import { ModelsPage } from '@/pages/ModelsPage';
import { ProvidersPage } from '@/pages/ProvidersPage';
import { PlatformsPage } from '@/pages/PlatformsPage';
import { MarketplacePage } from '@/pages/MarketplacePage';
import { BillingPage } from '@/pages/BillingPage';
import { SettingsPage } from '@/pages/SettingsPage';
import { AuditLogsPage } from '@/pages/AuditLogsPage';
import { ResourcesPage } from '@/pages/ResourcesPage';
import { ProfilesPage } from '@/pages/ProfilesPage';
import { CredentialsPage } from '@/pages/CredentialsPage';
import { ToastProvider } from '@/components/ui/Toaster';
import { ThemeProvider } from '@/components/theme/ThemeProvider';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

// Root route with layout
const rootRoute = createRootRoute({
  component: () => (
    <ThemeProvider>
      <ToastProvider>
        <DashboardLayout>
          <Outlet />
        </DashboardLayout>
      </ToastProvider>
    </ThemeProvider>
  ),
});

// Child routes
const overviewRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/',
  component: OverviewPage,
});

const modelsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: 'models',
  component: ModelsPage,
});

const providersRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: 'providers',
  component: ProvidersPage,
});

const platformsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: 'platforms',
  component: PlatformsPage,
});

const marketplaceRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: 'marketplace',
  component: MarketplacePage,
});

const billingRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: 'billing',
  component: BillingPage,
});

const settingsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: 'settings',
  component: SettingsPage,
});

const auditLogsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: 'audit-logs',
  component: AuditLogsPage,
});

const resourcesRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: 'resources',
  component: ResourcesPage,
});

const profilesRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: 'profiles',
  component: ProfilesPage,
});

const credentialsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: 'credentials',
  component: CredentialsPage,
});

const routeTree = rootRoute.addChildren([
  overviewRoute,
  modelsRoute,
  providersRoute,
  platformsRoute,
  marketplaceRoute,
  billingRoute,
  settingsRoute,
  auditLogsRoute,
  resourcesRoute,
  profilesRoute,
  credentialsRoute,
]);

const router = createRouter({ routeTree });

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router;
  }
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
}

export default App;