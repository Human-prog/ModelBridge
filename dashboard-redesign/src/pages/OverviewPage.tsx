import { Card, CardContent, CardHeader, CardTitle } from '@/components/Card';
import { Badge } from '@/components/Badge';
import { Button } from '@/components/Button';
import { cn } from '@/lib/utils';
import {
  Database,
  Server,
  Monitor,
  ShoppingBag,
  TrendingUp,
  TrendingDown,
  AlertTriangle,
  CheckCircle,
} from 'lucide-react';

type StatChangeType = 'positive' | 'negative' | 'neutral';

interface Stat {
  name: string;
  value: string;
  change: string;
  changeType: StatChangeType;
  icon: typeof Database;
  color: string;
  bgColor: string;
}

const stats: Stat[] = [
  {
    name: 'Total Models',
    value: '1,247',
    change: '+12.5%',
    changeType: 'positive' as const,
    icon: Database,
    color: 'text-accent',
    bgColor: 'bg-accent/10',
  },
  {
    name: 'Active Providers',
    value: '8',
    change: '+2',
    changeType: 'positive' as const,
    icon: Server,
    color: 'text-success',
    bgColor: 'bg-success/10',
  },
  {
    name: 'Connected Platforms',
    value: '3',
    change: '0',
    changeType: 'neutral' as const,
    icon: Monitor,
    color: 'text-warning',
    bgColor: 'bg-warning/10',
  },
  {
    name: 'Marketplace Plugins',
    value: '24',
    change: '+5 new',
    changeType: 'positive' as const,
    icon: ShoppingBag,
    color: 'text-info',
    bgColor: 'bg-accent/10',
  },
];

type ActivityType = 'success' | 'warning' | 'info' | 'error';

interface Activity {
  id: number;
  action: string;
  target: string;
  time: string;
  type: ActivityType;
  icon: typeof CheckCircle;
}

const recentActivity: Activity[] = [
  {
    id: 1,
    action: 'New model deployed',
    target: 'gpt-4-turbo',
    time: '2 minutes ago',
    type: 'success' as const,
    icon: CheckCircle,
  },
  {
    id: 2,
    action: 'Provider updated',
    target: 'Ollama v0.1.45',
    time: '15 minutes ago',
    type: 'info' as const,
    icon: Server,
  },
  {
    id: 3,
    action: 'Plugin installed',
    target: 'premium-filters',
    time: '1 hour ago',
    type: 'success' as const,
    icon: ShoppingBag,
  },
  {
    id: 4,
    action: 'API rate limit warning',
    target: 'Anthropic API',
    time: '3 hours ago',
    type: 'warning' as const,
    icon: AlertTriangle,
  },
  {
    id: 5,
    action: 'Platform connected',
    target: 'GitHub Copilot',
    time: '5 hours ago',
    type: 'success' as const,
    icon: Monitor,
  },
];

const systemHealth = [
  { name: 'API Latency', value: '127ms', status: 'good', threshold: '< 200ms' },
  { name: 'Error Rate', value: '0.02%', status: 'good', threshold: '< 1%' },
  { name: 'Uptime', value: '99.99%', status: 'good', threshold: '> 99.9%' },
  { name: 'Queue Depth', value: '23', status: 'warning', threshold: '< 100' },
];

export function OverviewPage() {
  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="page-title">Overview</h1>
          <p className="page-description">Monitor your ModelBridge deployment health and activity</p>
        </div>
        <Button variant="outline" size="sm">
          <CheckCircle className="mr-2 h-4 w-4" />
          Run Health Check
        </Button>
      </div>

      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
        {stats.map((stat) => (
          <Card key={stat.name} className="metric-card">
            <CardContent className="pt-0">
              <div className="flex items-center justify-between">
                <div>
                  <p className="metric-label">{stat.name}</p>
                  <p className="metric-value">{stat.value}</p>
                </div>
                <div className={cn('p-3 rounded-xl', stat.bgColor)}>
                  <stat.icon className={cn('h-6 w-6', stat.color)} aria-hidden="true" />
                </div>
              </div>
              <div className="metric-change">
                {stat.changeType === 'positive' && (
                  <>
                    <TrendingUp className="h-4 w-4 metric-change-positive" aria-hidden="true" />
                    <span className="metric-change-positive">{stat.change}</span>
                  </>
                )}
                {stat.changeType === 'negative' && (
                  <>
                    <TrendingDown className="h-4 w-4 metric-change-negative" aria-hidden="true" />
                    <span className="metric-change-negative">{stat.change}</span>
                  </>
                )}
                {stat.changeType === 'neutral' && (
                  <span className="text-foreground-tertiary">{stat.change}</span>
                )}
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center justify-between">
              Recent Activity
              <Button variant="ghost" size="sm">View All</Button>
            </CardTitle>
          </CardHeader>
          <CardContent className="pt-0">
            <div className="space-y-4">
              {recentActivity.map((activity) => (
                <div key={activity.id} className="flex items-start gap-3">
                  <div
                    className={cn(
                      'p-2 rounded-lg flex-shrink-0',
                      activity.type === 'success' && 'bg-success/10 text-success',
                      activity.type === 'warning' && 'bg-warning/10 text-warning',
                      activity.type === 'info' && 'bg-accent/10 text-accent',
                      activity.type === 'error' && 'bg-danger/10 text-danger'
                    )}
                  >
                    <activity.icon className="h-4 w-4" aria-hidden="true" />
                  </div>
                  <div className="flex-1 min-w-0">
                    <p className="text-sm font-medium text-foreground">{activity.action}</p>
                    <p className="text-sm text-foreground-secondary">{activity.target}</p>
                  </div>
                  <span className="text-xs text-foreground-tertiary whitespace-nowrap">{activity.time}</span>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center justify-between">
              System Health
              <Badge variant="success" size="sm">All Systems Operational</Badge>
            </CardTitle>
          </CardHeader>
          <CardContent className="pt-0">
            <div className="space-y-4">
              {systemHealth.map((metric) => (
                <div key={metric.name} className="flex items-center justify-between">
                  <div>
                    <p className="text-sm font-medium text-foreground">{metric.name}</p>
                    <p className="text-xs text-foreground-tertiary">Threshold: {metric.threshold}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-mono font-medium text-foreground">{metric.value}</span>
                    <Badge
                      variant={metric.status === 'good' ? 'success' : 'warning'}
                      size="sm"
                      dot
                    >
                      {metric.status === 'good' ? 'Healthy' : 'Warning'}
                    </Badge>
                  </div>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Quick Actions</CardTitle>
          </CardHeader>
          <CardContent className="pt-0">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Button variant="outline" className="h-auto p-4 flex flex-col items-center gap-2" onClick={() => window.location.href = '/models?action=add'}>
                <Database className="h-6 w-6" aria-hidden="true" />
                <span>Add Model</span>
              </Button>
              <Button variant="outline" className="h-auto p-4 flex flex-col items-center gap-2" onClick={() => window.location.href = '/providers'}>
                <Server className="h-6 w-6" aria-hidden="true" />
                <span>Configure Provider</span>
              </Button>
              <Button variant="outline" className="h-auto p-4 flex flex-col items-center gap-2" onClick={() => window.location.href = '/platforms'}>
                <Monitor className="h-6 w-6" aria-hidden="true" />
                <span>Connect Platform</span>
              </Button>
              <Button variant="outline" className="h-auto p-4 flex flex-col items-center gap-2" onClick={() => window.location.href = '/marketplace'}>
                <ShoppingBag className="h-6 w-6" aria-hidden="true" />
                <span>Browse Marketplace</span>
              </Button>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Subscription Status</CardTitle>
          </CardHeader>
          <CardContent className="pt-0">
            <div className="space-y-4">
              <div className="p-4 rounded-lg bg-accent/10 border border-accent/20">
                <div className="flex items-center justify-between mb-2">
                  <span className="font-medium text-foreground">ModelBridge Pro</span>
                  <Badge variant="info" size="sm">Trial</Badge>
                </div>
                <p className="text-sm text-foreground-secondary">14 days remaining</p>
                <div className="mt-3 h-2 bg-semantic-bg-secondary rounded-full overflow-hidden">
                  <div className="h-full bg-accent rounded-full transition-all" style={{ width: '53%' }} />
                </div>
                <p className="mt-1 text-xs text-foreground-tertiary">53% used</p>
              </div>
              <Button variant="outline" className="w-full" onClick={() => window.location.href = '/billing'}>
                Manage Subscription
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

export default OverviewPage;