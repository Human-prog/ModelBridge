import { Card, CardContent, CardHeader, CardTitle } from '@/components/Card';
import { Button } from '@/components/Button';
import { Badge } from '@/components/Badge';
import {
  CreditCard,
  DollarSign,
  TrendingUp,
  Download,
  Settings,
  AlertTriangle,
  CheckCircle,
} from 'lucide-react';

const usageData = [
  { month: 'Jan', requests: 125000, cost: 45.20 },
  { month: 'Feb', requests: 138000, cost: 52.80 },
  { month: 'Mar', requests: 142000, cost: 48.90 },
  { month: 'Apr', requests: 156000, cost: 61.40 },
  { month: 'May', requests: 168000, cost: 67.20 },
  { month: 'Jun', requests: 174000, cost: 72.80 },
];

const recentInvoices = [
  { id: 'INV-2024-001', date: 'Jun 1, 2024', amount: '$72.80', status: 'paid' },
  { id: 'INV-2024-002', date: 'May 1, 2024', amount: '$67.20', status: 'paid' },
  { id: 'INV-2024-003', date: 'Apr 1, 2024', amount: '$61.40', status: 'paid' },
  { id: 'INV-2024-004', date: 'Mar 1, 2024', amount: '$48.90', status: 'paid' },
  { id: 'INV-2024-005', date: 'Feb 1, 2024', amount: '$52.80', status: 'paid' },
  { id: 'INV-2024-006', date: 'Jan 1, 2024', amount: '$45.20', status: 'paid' },
];

export function BillingPage() {
  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="page-title">Billing</h1>
          <p className="page-description">Manage your subscription, payment methods, and view invoices</p>
        </div>
        <Button variant="outline">
          <Settings className="mr-2 h-4 w-4" aria-hidden="true" />
          Billing Settings
        </Button>
      </div>

      <div className="grid gap-4 md:grid-cols-4">
        <Card className="metric-card">
          <CardContent className="pt-0">
            <div className="flex items-center justify-between">
              <div>
                <p className="metric-label">Current Plan</p>
                <p className="metric-value">Pro</p>
              </div>
              <div className="p-3 rounded-xl bg-accent/10">
                <CreditCard className="h-6 w-6 text-accent" aria-hidden="true" />
              </div>
            </div>
            <div className="metric-change">
              <CheckCircle className="h-4 w-4 metric-change-positive" aria-hidden="true" />
              <span className="metric-change-positive">Active</span>
            </div>
          </CardContent>
        </Card>

        <Card className="metric-card">
          <CardContent className="pt-0">
            <div className="flex items-center justify-between">
              <div>
                <p className="metric-label">This Month's Cost</p>
                <p className="metric-value">$72.80</p>
              </div>
              <div className="p-3 rounded-xl bg-success/10">
                <DollarSign className="h-6 w-6 text-success" aria-hidden="true" />
              </div>
            </div>
            <div className="metric-change">
              <TrendingUp className="h-4 w-4 metric-change-positive" aria-hidden="true" />
              <span className="metric-change-positive">+8.3% vs last month</span>
            </div>
          </CardContent>
        </Card>

        <Card className="metric-card">
          <CardContent className="pt-0">
            <div className="flex items-center justify-between">
              <div>
                <p className="metric-label">API Requests</p>
                <p className="metric-value">174,000</p>
              </div>
              <div className="p-3 rounded-xl bg-warning/10">
                <TrendingUp className="h-6 w-6 text-warning" aria-hidden="true" />
              </div>
            </div>
            <div className="metric-change">
              <TrendingUp className="h-4 w-4 metric-change-positive" aria-hidden="true" />
              <span className="metric-change-positive">+3.6% vs last month</span>
            </div>
          </CardContent>
        </Card>

        <Card className="metric-card">
          <CardContent className="pt-0">
            <div className="flex items-center justify-between">
              <div>
                <p className="metric-label">Next Billing</p>
                <p className="metric-value">Jul 1, 2024</p>
              </div>
              <div className="p-3 rounded-xl bg-accent/10">
                <AlertTriangle className="h-6 w-6 text-accent" aria-hidden="true" />
              </div>
            </div>
            <div className="metric-change">
              <span className="text-foreground-tertiary">Auto-renew enabled</span>
            </div>
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center justify-between">
              Usage Overview
              <Button variant="ghost" size="sm">
                <Download className="mr-1 h-4 w-4" aria-hidden="true" />
                Export CSV
              </Button>
            </CardTitle>
          </CardHeader>
          <CardContent className="pt-0">
            <div className="space-y-4">
              {usageData.map((month) => (
                <div key={month.month} className="flex items-center justify-between">
                  <div className="flex items-center gap-4 min-w-[150px]">
                    <span className="font-medium text-foreground w-16">{month.month}</span>
                    <div className="h-8 bg-semantic-bg-secondary rounded-full overflow-hidden w-48">
                      <div
                        className="h-full bg-accent rounded-full transition-all"
                        style={{ width: `${(month.cost / 80) * 100}%` }}
                      />
                    </div>
                  </div>
                  <div className="text-right">
                    <p className="font-mono text-sm font-medium text-foreground">${month.cost.toFixed(2)}</p>
                    <p className="text-xs text-foreground-tertiary">{month.requests.toLocaleString()} requests</p>
                  </div>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Payment Method</CardTitle>
          </CardHeader>
          <CardContent className="pt-0">
            <div className="p-4 rounded-lg border border-border bg-semantic-bg-secondary">
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-6 rounded bg-gradient-to-r from-blue-600 to-blue-800 flex items-center justify-center">
                    <span className="text-white text-xs font-bold">VISA</span>
                  </div>
                  <div>
                    <p className="font-medium text-foreground">•••• •••• •••• 4242</p>
                    <p className="text-sm text-foreground-tertiary">Expires 12/2026</p>
                  </div>
                </div>
                <Badge variant="success" dot>Default</Badge>
              </div>
              <Button variant="outline" className="w-full">
                <Settings className="mr-2 h-4 w-4" aria-hidden="true" />
                Manage Payment Methods
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center justify-between">
            Recent Invoices
            <Button variant="ghost" size="sm">View All</Button>
          </CardTitle>
        </CardHeader>
        <CardContent className="pt-0">
          <div className="overflow-x-auto">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Invoice</th>
                  <th>Date</th>
                  <th>Amount</th>
                  <th>Status</th>
                  <th className="text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {recentInvoices.map((invoice) => (
                  <tr key={invoice.id}>
                    <td className="font-mono text-sm font-medium">{invoice.id}</td>
                    <td className="text-foreground-secondary">{invoice.date}</td>
                    <td className="font-mono text-sm font-medium">{invoice.amount}</td>
                    <td>
                      <Badge
                        variant={invoice.status === 'paid' ? 'success' : 'warning'}
                        dot
                        size="sm"
                      >
                        {invoice.status}
                      </Badge>
                    </td>
                    <td>
                      <div className="flex items-center justify-end gap-1">
                        <Button variant="ghost" size="icon" aria-label="Download invoice">
                          <Download className="h-4 w-4" />
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

export default BillingPage;