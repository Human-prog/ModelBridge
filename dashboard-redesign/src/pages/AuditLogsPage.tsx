import { Card, CardContent, CardHeader, CardTitle } from '@/components/Card';
import { Button } from '@/components/Button';
import { Input } from '@/components/Input';
import { Badge } from '@/components/Badge';
import {
  Search,
  Download,
  ExternalLink,
  AlertTriangle,
  Info,
  User,
  Server,
  ChevronDown,
  ChevronUp,
} from 'lucide-react';
import { useState } from 'react';

const auditLogs = [
  { id: 'AUD-001', timestamp: '2024-06-15 14:32:18', user: 'john@example.com', action: 'Model Deployed', resource: 'gpt-4-turbo', status: 'success', ip: '192.168.1.100' },
  { id: 'AUD-002', timestamp: '2024-06-15 14:28:45', user: 'jane@example.com', action: 'Provider Updated', resource: 'Ollama', status: 'success', ip: '192.168.1.101' },
  { id: 'AUD-003', timestamp: '2024-06-15 14:15:22', user: 'admin@example.com', action: 'API Key Created', resource: 'Production API', status: 'success', ip: '10.0.0.50' },
  { id: 'AUD-004', timestamp: '2024-06-15 13:52:10', user: 'john@example.com', action: 'Platform Connected', resource: 'VS Code', status: 'success', ip: '192.168.1.100' },
  { id: 'AUD-005', timestamp: '2024-06-15 13:45:33', user: 'unknown', action: 'Failed Login', resource: 'Authentication', status: 'failed', ip: '203.0.113.45' },
  { id: 'AUD-006', timestamp: '2024-06-15 13:30:01', user: 'jane@example.com', action: 'Plugin Installed', resource: 'premium-filters', status: 'success', ip: '192.168.1.101' },
  { id: 'AUD-007', timestamp: '2024-06-15 13:12:44', user: 'system', action: 'Rate Limit Exceeded', resource: 'Anthropic API', status: 'warning', ip: '10.0.0.10' },
  { id: 'AUD-008', timestamp: '2024-06-15 12:58:20', user: 'admin@example.com', action: 'User Role Changed', resource: 'john@example.com', status: 'success', ip: '10.0.0.50' },
];

const actions = ['All', 'Model Deployed', 'Provider Updated', 'API Key Created', 'Platform Connected', 'Failed Login', 'Plugin Installed', 'Rate Limit Exceeded', 'User Role Changed'];
const statuses = ['All', 'success', 'failed', 'warning'];

export function AuditLogsPage() {
  const [search, setSearch] = useState('');
  const [actionFilter, setActionFilter] = useState('All');
  const [statusFilter, setStatusFilter] = useState('All');
  const [sortColumn, setSortColumn] = useState<'timestamp' | 'user' | 'action' | 'resource' | 'status' | 'ip'>('timestamp');
  const [sortDirection, setSortDirection] = useState<'asc' | 'desc'>('desc');

  const filteredLogs = auditLogs
    .filter((log) =>
      log.id.toLowerCase().includes(search.toLowerCase()) ||
      log.user.toLowerCase().includes(search.toLowerCase()) ||
      log.resource.toLowerCase().includes(search.toLowerCase()) ||
      log.ip.includes(search)
    )
    .filter((log) => actionFilter === 'All' || log.action === actionFilter)
    .filter((log) => statusFilter === 'All' || log.status === statusFilter)
    .sort((a, b) => {
      const aVal = a[sortColumn];
      const bVal = b[sortColumn];
      if (aVal < bVal) return sortDirection === 'asc' ? -1 : 1;
      if (aVal > bVal) return sortDirection === 'asc' ? 1 : -1;
      return 0;
    });

  const handleSort = (column: typeof sortColumn) => {
    if (sortColumn === column) {
      setSortDirection(sortDirection === 'asc' ? 'desc' : 'asc');
    } else {
      setSortColumn(column);
      setSortDirection('desc');
    }
  };

  const SortIcon = ({ column }: { column: typeof sortColumn }) => {
    if (sortColumn !== column) return <ChevronDown className="h-4 w-4 text-foreground-tertiary" />;
    return sortDirection === 'asc' ? <ChevronUp className="h-4 w-4 text-accent" /> : <ChevronDown className="h-4 w-4 text-accent" />;
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <div>
          <h1 className="page-title">Audit Logs</h1>
          <p className="page-description">Track all system activities and user actions</p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline">
            <Download className="mr-2 h-4 w-4" aria-hidden="true" />
            Export CSV
          </Button>
          <Button variant="outline">
            <ExternalLink className="mr-2 h-4 w-4" aria-hidden="true" />
            View Raw Logs
          </Button>
        </div>
      </div>

      <Card>
        <CardHeader className="pb-2">
          <CardTitle>Filters</CardTitle>
        </CardHeader>
        <CardContent className="pt-0">
          <div className="flex flex-wrap items-center gap-4">
            <div className="relative flex-1 min-w-[200px]">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-foreground-tertiary" />
              <Input
                placeholder="Search logs..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="pl-10"
                aria-label="Search audit logs"
              />
            </div>
            <select
              value={actionFilter}
              onChange={(e) => setActionFilter(e.target.value)}
              className="w-48 px-3 py-2 text-sm bg-semantic-bg-primary border border-border rounded-lg focus:outline-none focus:ring-2 focus:ring-accent/40"
              aria-label="Filter by action"
            >
              {actions.map((a) => <option key={a} value={a}>{a}</option>)}
            </select>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="w-36 px-3 py-2 text-sm bg-semantic-bg-primary border border-border rounded-lg focus:outline-none focus:ring-2 focus:ring-accent/40"
              aria-label="Filter by status"
            >
              {statuses.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
            <Button variant="outline" onClick={() => { setSearch(''); setActionFilter('All'); setStatusFilter('All'); }}>
              Clear Filters
            </Button>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="pt-0">
          <div className="overflow-x-auto">
            <table className="data-table">
              <thead>
                <tr>
                  <th onClick={() => handleSort('timestamp')} className="cursor-pointer select-none flex items-center gap-1">
                    Timestamp <SortIcon column="timestamp" />
                  </th>
                  <th onClick={() => handleSort('user')} className="cursor-pointer select-none flex items-center gap-1">
                    User <SortIcon column="user" />
                  </th>
                  <th onClick={() => handleSort('action')} className="cursor-pointer select-none flex items-center gap-1">
                    Action <SortIcon column="action" />
                  </th>
                  <th onClick={() => handleSort('resource')} className="cursor-pointer select-none flex items-center gap-1">
                    Resource <SortIcon column="resource" />
                  </th>
                  <th onClick={() => handleSort('status')} className="cursor-pointer select-none flex items-center gap-1">
                    Status <SortIcon column="status" />
                  </th>
                  <th onClick={() => handleSort('ip')} className="cursor-pointer select-none flex items-center gap-1">
                    IP Address <SortIcon column="ip" />
                  </th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {filteredLogs.map((log) => (
                  <tr key={log.id}>
                    <td className="font-mono text-sm whitespace-nowrap">{log.timestamp}</td>
                    <td>
                      <div className="flex items-center gap-2">
                        <div className="w-6 h-6 rounded-full bg-semantic-bg-secondary flex items-center justify-center">
                          {log.user === 'system' ? (
                            <Server className="h-3 w-3 text-foreground-tertiary" />
                          ) : log.user === 'unknown' ? (
                            <AlertTriangle className="h-3 w-3 text-warning" />
                          ) : (
                            <User className="h-3 w-3 text-foreground-tertiary" />
                          )}
                        </div>
                        <span className="font-medium">{log.user}</span>
                      </div>
                    </td>
                    <td>
                      <Badge variant="default" size="sm">{log.action}</Badge>
                    </td>
                    <td className="font-mono text-sm">{log.resource}</td>
                    <td>
                      <Badge
                        variant={
                          log.status === 'success' ? 'success' :
                          log.status === 'failed' ? 'danger' :
                          'warning'
                        }
                        dot
                        size="sm"
                      >
                        {log.status}
                      </Badge>
                    </td>
                    <td className="font-mono text-sm text-foreground-secondary">{log.ip}</td>
                    <td>
                      <Button variant="ghost" size="icon" aria-label="View details">
                        <Info className="h-4 w-4" />
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex items-center justify-between p-4 border-t border-border">
            <p className="text-sm text-foreground-secondary">
              Showing {filteredLogs.length} of {auditLogs.length} entries
            </p>
            <div className="flex items-center gap-2">
              <Button variant="outline" size="sm" disabled>Previous</Button>
              <Button variant="outline" size="sm" disabled>Next</Button>
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

export default AuditLogsPage;