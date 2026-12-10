import { Card, CardContent, CardHeader, CardTitle } from '@/components/Card';
import { Button } from '@/components/Button';
import { Input } from '@/components/Input';
import { Badge } from '@/components/Badge';
import {
  Search,
  Plus,
  Edit,
  Trash2,
  Copy,
  Eye,
  EyeOff,
  Shield,
  AlertTriangle,
  CheckCircle,
  XCircle,
  Key as KeyIcon,
  User,
  Server,
  Database,
  Globe,
} from 'lucide-react';
import { useState } from 'react';

const credentials = [
  { id: 'cred-1', name: 'OpenAI API Key', type: 'api-key', provider: 'OpenAI', status: 'valid', lastTested: '2 min ago', scopes: ['chat', 'completions', 'embeddings'] },
  { id: 'cred-2', name: 'Anthropic API Key', type: 'api-key', provider: 'Anthropic', status: 'valid', lastTested: '5 min ago', scopes: ['messages', 'completions'] },
  { id: 'cred-3', name: 'GitHub Token', type: 'oauth', provider: 'GitHub', status: 'valid', lastTested: '1 hour ago', scopes: ['repo', 'workflow', 'read:org'] },
  { id: 'cred-4', name: 'AWS Credentials', type: 'access-key', provider: 'AWS', status: 'expired', lastTested: '2 days ago', scopes: ['bedrock', 's3', 'lambda'] },
  { id: 'cred-5', name: 'Google Cloud Key', type: 'service-account', provider: 'Google Cloud', status: 'valid', lastTested: '30 min ago', scopes: ['vertex-ai', 'storage', 'logging'] },
  { id: 'cred-6', name: 'Hugging Face Token', type: 'api-key', provider: 'Hugging Face', status: 'invalid', lastTested: '1 week ago', scopes: ['inference', 'datasets'] },
];

const typeOptions = ['All', 'api-key', 'oauth', 'access-key', 'service-account'];

export function CredentialsPage() {
  const [search, setSearch] = useState('');
  const [typeFilter, setTypeFilter] = useState('All');
  const [showValues, setShowValues] = useState<Record<string, boolean>>({});

  const filteredCredentials = credentials.filter((c) =>
    c.name.toLowerCase().includes(search.toLowerCase()) ||
    c.provider.toLowerCase().includes(search.toLowerCase()) ||
    c.type.toLowerCase().includes(search.toLowerCase())
  ).filter((c) => typeFilter === 'All' || c.type === typeFilter);

  const getTypeIcon = (type: string) => {
    switch (type) {
      case 'api-key': return <KeyIcon className="h-5 w-5 text-accent" />;
      case 'oauth': return <User className="h-5 w-5 text-success" />;
      case 'access-key': return <Database className="h-5 w-5 text-warning" />;
      case 'service-account': return <Server className="h-5 w-5 text-info" />;
      default: return <KeyIcon className="h-5 w-5 text-foreground-tertiary" />;
    }
  };

  const getStatusBadge = (status: string) => {
    switch (status) {
      case 'valid': return <Badge variant="success" dot size="sm">Valid</Badge>;
      case 'expired': return <Badge variant="warning" dot size="sm">Expired</Badge>;
      case 'invalid': return <Badge variant="danger" dot size="sm">Invalid</Badge>;
      default: return <Badge variant="default" dot size="sm">{status}</Badge>;
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <div>
          <h1 className="page-title">Credentials</h1>
          <p className="page-description">Manage API keys, tokens, and service credentials securely</p>
        </div>
        <Button>
          <Plus className="mr-2 h-4 w-4" aria-hidden="true" />
          Add Credential
        </Button>
      </div>

      <div className="flex items-center gap-4 p-4 rounded-lg bg-warning/10 border border-warning/20">
        <AlertTriangle className="h-5 w-5 text-warning flex-shrink-0" aria-hidden="true" />
        <div className="flex-1">
          <p className="font-medium text-warning">Security Notice</p>
          <p className="text-sm text-foreground-secondary">
            Credentials are encrypted at rest. Never share or commit them to version control.
            Rotate keys regularly and revoke unused credentials.
          </p>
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
                placeholder="Search credentials..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="pl-10"
                aria-label="Search credentials"
              />
            </div>
            <select
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value)}
              className="w-40 px-3 py-2 text-sm bg-semantic-bg-primary border border-border rounded-lg focus:outline-none focus:ring-2 focus:ring-accent/40"
              aria-label="Filter by type"
            >
              {typeOptions.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
            <Button variant="outline" onClick={() => { setSearch(''); setTypeFilter('All'); }}>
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
                  <th>Credential</th>
                  <th>Type</th>
                  <th>Provider</th>
                  <th>Status</th>
                  <th>Last Tested</th>
                  <th>Scopes</th>
                  <th className="text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredCredentials.map((cred) => (
                  <tr key={cred.id}>
                    <td>
                      <div className="flex items-center gap-3">
                        <div className="w-10 h-10 rounded-lg bg-semantic-bg-secondary flex items-center justify-center">
                          {getTypeIcon(cred.type)}
                        </div>
                        <div>
                          <p className="font-medium text-foreground">{cred.name}</p>
                          <p className="text-xs text-foreground-tertiary">{cred.id}</p>
                        </div>
                      </div>
                    </td>
                    <td>
                      <Badge variant="default" size="sm">{cred.type}</Badge>
                    </td>
                    <td>
                      <div className="flex items-center gap-2">
                        <div className="w-6 h-6 rounded-full bg-semantic-bg-secondary flex items-center justify-center">
                          {cred.provider === 'OpenAI' ? <Globe className="h-3 w-3 text-green-500" /> :
                           cred.provider === 'Anthropic' ? <Shield className="h-3 w-3 text-orange-500" /> :
                           cred.provider === 'GitHub' ? <User className="h-3 w-3 text-gray-500" /> :
                           cred.provider === 'AWS' ? <Database className="h-3 w-3 text-orange-600" /> :
                           cred.provider === 'Google Cloud' ? <Globe className="h-3 w-3 text-blue-500" /> :
                           <KeyIcon className="h-3 w-3 text-purple-500" />}
                        </div>
                        <span className="font-medium">{cred.provider}</span>
                      </div>
                    </td>
                    <td>{getStatusBadge(cred.status)}</td>
                    <td className="text-foreground-secondary">{cred.lastTested}</td>
                    <td>
                      <div className="flex flex-wrap gap-1">
                        {cred.scopes.map((scope) => (
                          <Badge key={scope} variant="outline" size="sm">{scope}</Badge>
                        ))}
                      </div>
                    </td>
                    <td>
                      <div className="flex items-center justify-end gap-1">
                        <Button
                          variant="ghost"
                          size="icon"
                          aria-label={showValues[cred.id] ? 'Hide value' : 'Show value'}
                          onClick={() => setShowValues({ ...showValues, [cred.id]: !showValues[cred.id] })}
                        >
                          {showValues[cred.id] ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                        </Button>
                        <Button variant="ghost" size="icon" aria-label="Copy value">
                          <Copy className="h-4 w-4" />
                        </Button>
                        <Button variant="ghost" size="icon" aria-label="Test credential">
                          <CheckCircle className="h-4 w-4 text-success" />
                        </Button>
                        <Button variant="ghost" size="icon" aria-label="Edit credential">
                          <Edit className="h-4 w-4" />
                        </Button>
                        <Button variant="ghost" size="icon" aria-label="Delete credential">
                          <Trash2 className="h-4 w-4 text-danger" />
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex items-center justify-between p-4 border-t border-border">
            <p className="text-sm text-foreground-secondary">
              Showing {filteredCredentials.length} of {credentials.length} credentials
            </p>
            <div className="flex items-center gap-2">
              <Button variant="outline" size="sm" disabled>Previous</Button>
              <Button variant="outline" size="sm" disabled>Next</Button>
            </div>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center justify-between">
            Credential Health
            <Badge variant="outline" size="sm">4/6 Valid</Badge>
          </CardTitle>
        </CardHeader>
        <CardContent className="pt-0">
          <div className="grid gap-4 md:grid-cols-3">
            <div className="p-4 rounded-lg border border-success/20 bg-success/5">
              <div className="flex items-center justify-between mb-2">
                <p className="font-medium text-success">Valid Credentials</p>
                <CheckCircle className="h-5 w-5 text-success" />
              </div>
              <p className="text-3xl font-bold text-success">4</p>
              <p className="text-sm text-foreground-tertiary">Ready to use</p>
            </div>
            <div className="p-4 rounded-lg border border-warning/20 bg-warning/5">
              <div className="flex items-center justify-between mb-2">
                <p className="font-medium text-warning">Expired</p>
                <AlertTriangle className="h-5 w-5 text-warning" />
              </div>
              <p className="text-3xl font-bold text-warning">1</p>
              <p className="text-sm text-foreground-tertiary">Needs rotation</p>
            </div>
            <div className="p-4 rounded-lg border border-destructive/20 bg-destructive/5">
              <div className="flex items-center justify-between mb-2">
                <p className="font-medium text-destructive">Invalid</p>
                <XCircle className="h-5 w-5 text-destructive" />
              </div>
              <p className="text-3xl font-bold text-destructive">1</p>
              <p className="text-sm text-foreground-tertiary">Needs attention</p>
            </div>
          </div>
          <Button variant="outline" className="w-full mt-4">
            <Shield className="mr-2 h-4 w-4" />
            Run Full Health Check
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}

export default CredentialsPage;