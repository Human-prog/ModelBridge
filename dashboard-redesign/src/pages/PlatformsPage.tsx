import { Card, CardContent, CardHeader, CardTitle } from '@/components/Card';
import { Button } from '@/components/Button';
import { Input } from '@/components/Input';
import { Badge } from '@/components/Badge';
import {
  Plus,
  Search,
  Edit,
  Trash2,
  Monitor,
  Wifi,
  WifiOff,
  ExternalLink,
  RefreshCw,
} from 'lucide-react';
import { useState } from 'react';

const platforms = [
  { id: 'vscode', name: 'VS Code', type: 'IDE', status: 'connected', users: 45, lastSync: '1 min ago' },
  { id: 'jetbrains', name: 'JetBrains IDEs', type: 'IDE', status: 'connected', users: 23, lastSync: '5 min ago' },
  { id: 'github-copilot', name: 'GitHub Copilot', type: 'Extension', status: 'connected', users: 67, lastSync: '2 min ago' },
  { id: 'cursor', name: 'Cursor', type: 'IDE', status: 'disconnected', users: 12, lastSync: 'Never' },
  { id: 'zed', name: 'Zed', type: 'Editor', status: 'error', users: 3, lastSync: '1 hour ago' },
  { id: 'neovim', name: 'Neovim', type: 'Editor', status: 'connected', users: 8, lastSync: '10 min ago' },
];

export function PlatformsPage() {
  const [search, setSearch] = useState('');

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <div>
          <h1 className="page-title">Platforms</h1>
          <p className="page-description">Manage connected IDEs and development platforms</p>
        </div>
        <Button>
          <Plus className="mr-2 h-4 w-4" aria-hidden="true" />
          Connect Platform
        </Button>
      </div>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between pb-2">
          <CardTitle>Connected Platforms</CardTitle>
          <div className="relative">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-foreground-tertiary" />
            <Input
              placeholder="Search platforms..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-64 pl-10"
              aria-label="Search platforms"
            />
          </div>
        </CardHeader>
        <CardContent className="pt-0">
          <div className="overflow-x-auto">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Platform</th>
                  <th>Type</th>
                  <th>Status</th>
                  <th>Active Users</th>
                  <th>Last Sync</th>
                  <th className="text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {platforms
                  .filter((p) => p.name.toLowerCase().includes(search.toLowerCase()))
                  .map((platform) => (
                    <tr key={platform.id}>
                      <td>
                        <div className="flex items-center gap-3">
                          <Monitor className="h-5 w-5 text-foreground-tertiary" />
                          <div>
                            <p className="font-medium text-foreground">{platform.name}</p>
                            <p className="text-xs text-foreground-tertiary">{platform.id}</p>
                          </div>
                        </div>
                      </td>
                      <td><Badge variant="default" size="sm">{platform.type}</Badge></td>
                      <td>
                        <Badge
                          variant={
                            platform.status === 'connected' ? 'success' :
                            platform.status === 'error' ? 'danger' :
                            'default'
                          }
                          dot
                          size="sm"
                        >
                          {platform.status}
                        </Badge>
                      </td>
                      <td className="font-mono text-sm">{platform.users}</td>
                      <td className="text-foreground-secondary">{platform.lastSync}</td>
                      <td>
                        <div className="flex items-center justify-end gap-1">
                          <Button variant="ghost" size="icon" aria-label="Edit platform">
                            <Edit className="h-4 w-4" />
                          </Button>
                          <Button variant="ghost" size="icon" aria-label="Test connection">
                            {platform.status === 'connected' ? <Wifi className="h-4 w-4 text-success" /> : <WifiOff className="h-4 w-4 text-danger" />}
                          </Button>
                          <Button variant="ghost" size="icon" aria-label="Sync now">
                            <RefreshCw className="h-4 w-4" />
                          </Button>
                          <Button variant="ghost" size="icon" aria-label="View platform">
                            <ExternalLink className="h-4 w-4" />
                          </Button>
                          <Button variant="ghost" size="icon" aria-label="Disconnect platform">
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

export default PlatformsPage;