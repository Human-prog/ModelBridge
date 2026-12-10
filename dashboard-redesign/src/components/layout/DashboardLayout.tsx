import { Link, useLocation } from '@tanstack/react-router';
import { useState, type ReactNode } from 'react';
import { cn } from '@/lib/utils';
import {
  LayoutDashboard,
  Database,
  Server,
  Monitor,
  ShoppingBag,
  CreditCard,
  Settings,
  FileText,
  Activity,
  User,
  Key,
  ChevronLeft,
  ChevronRight,
  Menu,
  Sun,
  Moon,
  Monitor as MonitorIcon,
} from 'lucide-react';
import { useTheme } from '@/components/theme/ThemeProvider';
import { Button } from '@/components/Button';
import { Badge } from '@/components/Badge';

const navigation = [
  { name: 'Overview', href: '/', icon: LayoutDashboard },
  { name: 'Models', href: '/models', icon: Database },
  { name: 'Providers', href: '/providers', icon: Server },
  { name: 'Platforms', href: '/platforms', icon: Monitor },
  { name: 'Marketplace', href: '/marketplace', icon: ShoppingBag, badge: 'New' },
  { name: 'Billing', href: '/billing', icon: CreditCard },
  { name: 'Settings', href: '/settings', icon: Settings },
  { name: 'Audit Logs', href: '/audit-logs', icon: FileText },
  { name: 'Resources', href: '/resources', icon: Activity },
  { name: 'Profiles', href: '/profiles', icon: User },
  { name: 'Credentials', href: '/credentials', icon: Key },
];

export function Sidebar({ collapsed, onToggle }: { collapsed: boolean; onToggle: () => void }) {
  const location = useLocation();
  const currentPath = location.pathname;

  return (
    <aside
      className={cn(
        'fixed left-0 top-0 z-40 h-full bg-semantic-bg-primary border-r border-border transition-all duration-200',
        'flex flex-col',
        collapsed ? 'w-16' : 'w-64'
      )}
      aria-label="Main navigation"
    >
      <div className="flex h-16 items-center justify-between px-4 border-b border-border">
        {!collapsed && (
          <Link to="/" className="flex items-center gap-2" aria-label="ModelBridge Home">
            <div className="w-8 h-8 rounded-lg bg-accent flex items-center justify-center">
              <MonitorIcon className="w-5 h-5 text-white" aria-hidden="true" />
            </div>
            <span className="font-semibold text-lg text-foreground">ModelBridge</span>
          </Link>
        )}
        <Button
          variant="ghost"
          size="icon"
          onClick={onToggle}
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          className={cn(collapsed && 'mx-auto')}
        >
          {collapsed ? <ChevronRight className="h-5 w-5" /> : <ChevronLeft className="h-5 w-5" />}
        </Button>
      </div>

      <nav className="flex-1 overflow-y-auto px-2 py-4 space-y-1" role="navigation" aria-label="Sidebar">
        {navigation.map((item) => {
          const isActive = currentPath === item.href || (item.href !== '/' && currentPath.startsWith(item.href));
          return (
            <Link
              key={item.name}
              to={item.href}
              className={cn(
                'flex items-center gap-3 rounded-lg px-3 py-2.5 transition-colors',
                'focus:outline-none focus:ring-2 focus:ring-accent/40 focus:ring-offset-2 focus:ring-offset-background',
                isActive
                  ? 'bg-accent/10 text-accent'
                  : 'text-foreground-secondary hover:bg-semantic-bg-secondary hover:text-foreground',
                collapsed && 'justify-center'
              )}
              aria-current={isActive ? 'page' : undefined}
              title={collapsed ? item.name : undefined}
            >
              <item.icon className="h-5 w-5 flex-shrink-0" aria-hidden="true" />
              {!collapsed && (
                <>
                  <span className="font-medium truncate">{item.name}</span>
                  {item.badge && <Badge variant="info" size="sm">{item.badge}</Badge>}
                </>
              )}
            </Link>
          );
        })}
      </nav>

      <div className="p-4 border-t border-border">
        {!collapsed && (
          <div className="space-y-2">
            <div className="flex items-center gap-3 px-3 py-2 rounded-lg bg-semantic-bg-secondary">
              <div className="w-8 h-8 rounded-full bg-accent/20 flex items-center justify-center">
                <MonitorIcon className="w-4 h-4 text-accent" aria-hidden="true" />
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-sm font-medium text-foreground truncate">ModelBridge Pro</p>
                <p className="text-xs text-foreground-tertiary">Trial: 14 days left</p>
              </div>
            </div>
            <Button variant="outline" size="sm" className="w-full" onClick={() => window.location.href = '/billing'}>
              Upgrade to Pro
            </Button>
          </div>
        )}
      </div>
    </aside>
  );
}

interface HeaderProps {
  onMenuClick: () => void;
  collapsed: boolean;
}

export function Header({ onMenuClick, collapsed }: HeaderProps) {
  const { resolvedTheme, setTheme } = useTheme();

  return (
    <header
      className={cn(
        'fixed top-0 right-0 z-30 h-16 bg-semantic-bg-primary/80 backdrop-blur-lg border-b border-border',
        'flex items-center justify-between px-4 sm:px-6',
        collapsed ? 'left-16' : 'left-64',
        'transition-all duration-200'
      )}
      role="banner"
    >
      <div className="flex items-center gap-4">
        <Button variant="ghost" size="icon" onClick={onMenuClick} className="lg:hidden" aria-label="Open menu">
          <Menu className="h-5 w-5" aria-hidden="true" />
        </Button>
      </div>

      <div className="flex items-center gap-3 ml-auto">
        <Button
          variant="ghost"
          size="icon"
          onClick={() => setTheme(resolvedTheme === 'dark' ? 'light' : 'dark')}
          aria-label={resolvedTheme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
          title={resolvedTheme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
        >
          {resolvedTheme === 'dark' ? <Sun className="h-5 w-5" /> : <Moon className="h-5 w-5" />}
        </Button>

        <div className="w-px h-6 bg-border mx-2" aria-hidden="true" />

        <div className="flex items-center gap-3 pl-3">
          <div className="w-8 h-8 rounded-full bg-accent/20 flex items-center justify-center">
            <MonitorIcon className="w-4 h-4 text-accent" aria-hidden="true" />
          </div>
          <div className="hidden sm:block text-right">
            <p className="text-sm font-medium text-foreground">Admin</p>
            <p className="text-xs text-foreground-tertiary">Administrator</p>
          </div>
        </div>
      </div>
    </header>
  );
}

interface DashboardLayoutProps {
  children: ReactNode;
}

export function DashboardLayout({ children }: DashboardLayoutProps) {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const location = useLocation();
  const currentPath = location.pathname;

  return (
    <div className="min-h-screen bg-background">
      <Sidebar collapsed={sidebarCollapsed} onToggle={() => setSidebarCollapsed(!sidebarCollapsed)} />
      <Header
        onMenuClick={() => setMobileSidebarOpen(true)}
        collapsed={sidebarCollapsed}
      />

      <main
        className={cn(
          'pt-16 min-h-screen transition-all duration-200',
          sidebarCollapsed ? 'ml-16' : 'ml-64'
        )}
        role="main"
        id="main-content"
      >
        <div className="p-4 sm:p-6 lg:p-8">
          {children}
        </div>
      </main>

      {mobileSidebarOpen && (
        <div
          className="fixed inset-0 z-50 lg:hidden"
          onClick={() => setMobileSidebarOpen(false)}
          aria-hidden="true"
        >
          <div className="absolute inset-0 bg-black/50" />
          <aside className="absolute left-0 top-0 z-40 h-full w-64 bg-semantic-bg-primary border-r border-border shadow-xl">
            <div className="flex h-16 items-center justify-between px-4 border-b border-border">
              <Link to="/" className="flex items-center gap-2" aria-label="ModelBridge Home">
                <div className="w-8 h-8 rounded-lg bg-accent flex items-center justify-center">
                  <MonitorIcon className="w-5 h-5 text-white" aria-hidden="true" />
                </div>
                <span className="font-semibold text-lg text-foreground">ModelBridge</span>
              </Link>
              <Button
                variant="ghost"
                size="icon"
                onClick={() => setMobileSidebarOpen(false)}
                aria-label="Close sidebar"
              >
                <ChevronLeft className="h-5 w-5" />
              </Button>
            </div>
            <nav className="flex-1 overflow-y-auto px-2 py-4 space-y-1" role="navigation" aria-label="Sidebar">
              {navigation.map((item) => {
                const isActive = currentPath === item.href || (item.href !== '/' && currentPath.startsWith(item.href));
                return (
                  <Link
                    key={item.name}
                    to={item.href}
                    onClick={() => setMobileSidebarOpen(false)}
                    className={cn(
                      'flex items-center gap-3 rounded-lg px-3 py-2.5 transition-colors',
                      'focus:outline-none focus:ring-2 focus:ring-accent/40 focus:ring-offset-2 focus:ring-offset-background',
                      isActive
                        ? 'bg-accent/10 text-accent'
                        : 'text-foreground-secondary hover:bg-semantic-bg-secondary hover:text-foreground'
                    )}
                    aria-current={isActive ? 'page' : undefined}
                  >
                    <item.icon className="h-5 w-5 flex-shrink-0" aria-hidden="true" />
                    <span className="font-medium truncate">{item.name}</span>
                    {item.badge && <Badge variant="info" size="sm">{item.badge}</Badge>}
                  </Link>
                );
              })}
            </nav>
          </aside>
        </div>
      )}
    </div>
  );
}

export default DashboardLayout;