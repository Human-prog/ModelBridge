import { Card, CardContent, CardHeader, CardTitle } from '@/components/Card';
import { Button } from '@/components/Button';
import { Input } from '@/components/Input';
import { Badge } from '@/components/Badge';
import {
  Plus,
  Search,
  Edit,
  Trash2,
  Server,
  ExternalLink,
  Wifi,
  WifiOff,
} from 'lucide-react';
import { useState } from 'react';

const providers = [
  { id: 'openai', name: 'OpenAI', type: 'cloud', status: 'connected', models: 12, lastSync: '2 min ago' },
  { id: 'anthropic', name: 'Anthropic', type: 'cloud', status: 'connected', models: 8, lastSync: '5 min ago' },
  { id: 'ollama', name: 'Ollama', type: 'local', status: 'connected', models: 24, lastSync: '1 min ago' },
  { id: 'mistral', name: 'Mistral', type: 'cloud', status: 'error', models: 6, lastSync: 'Never' },
  { id: 'google', name: 'Google AI', type: 'cloud', status: 'disconnected', models: 4, lastSync: '2 hours ago' },
  { id: 'cohere', name: 'Cohere', type: 'cloud', status: 'connected', models: 5, lastSync: '10 min ago' },
];

export function ProvidersPage() {
  const [search, setSearch] = useState('');

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <div>
          <h1 className="page-title">Providers</h1>
          <p className="page-description">Configure and manage AI model providers</p>
        </div>
        <Button>
          <Plus className="mr-2 h-4 w-4" aria-hidden="true" />
          Add Provider
        </Button>
      </div>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between pb-2">
          <CardTitle>Configured Providers</CardTitle>
          <div className="relative">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-foreground-tertiary" />
            <Input
              placeholder="Search providers..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-64 pl-10"
              aria-label="Search providers"
            />
          </div>
        </CardHeader>
        <CardContent className="pt-0">
          <div className="overflow-x-auto">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Provider</th>
                  <th>Type</th>
                  <th>Status</th>
                  <th>Models</th>
                  <th>Last Sync</th>
                  <th className="text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {providers
                  .filter((p) => p.name.toLowerCase().includes(search.toLowerCase()))
                  .map((provider) => (
                    <tr key={provider.id}>
                      <td>
                        <div className="flex items-center gap-3">
                          <Server className="h-5 w-5 text-foreground-tertiary" />
                          <div>
                            <p className="font-medium text-foreground">{provider.name}</p>
                            <p className="text-xs text-foreground-tertiary">{provider.id}</p>
                          </div>
                        </div>
                      </td>
                      <td>
                        <Badge variant={provider.type === 'local' ? 'info' : 'default'} size="sm">
                          {provider.type}
                        </Badge>
                      </td>
                      <td>
                        <Badge
                          variant={
                            provider.status === 'connected' ? 'success' :
                            provider.status === 'error' ? 'danger' :
                            'default'
                          }
                          dot
                          size="sm"
                        >
                          {provider.status}
                        </Badge>
                      </td>
                      <td className="font-mono text-sm">{provider.models}</td>
                      <td className="text-foreground-secondary">{provider.lastSync}</td>
                      <td>
                        <div className="flex items-center justify-end gap-1">
                          <Button variant="ghost" size="icon" aria-label="Edit provider">
                            <Edit className="h-4 w-4" />
                          </Button>
                          <Button variant="ghost" size="icon" aria-label="Test connection">
                            {provider.status === 'connected' ? <Wifi className="h-4 w-4 text-success" /> : <WifiOff className="h-4 w-4 text-danger" />}
                          </Button>
                          <Button variant="ghost" size="icon" aria-label="View on provider">
                            <ExternalLink className="h-4 w-4" />
                          </Button>
                          <Button variant="ghost" size="icon" aria-label="Delete provider">
                            <Trash2 className="h-4 w-4 text-danger" />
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

export default ProvidersPage;