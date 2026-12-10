import { Card, CardContent, CardHeader, CardTitle } from '@/components/Card';
import { Button } from '@/components/Button';
import { Input } from '@/components/Input';
import { Badge } from '@/components/Badge';
import {
  Plus,
  Search,
  Edit,
  Trash2,
  Database,
  Download,
  ExternalLink,
  ChevronDown,
  ChevronUp,
} from 'lucide-react';
import { useState } from 'react';

const models = [
  { id: 'gpt-4-turbo', name: 'GPT-4 Turbo', provider: 'OpenAI', status: 'active', context: '128k', cost: '$0.01/1k', lastUsed: '2 min ago' },
  { id: 'claude-3-opus', name: 'Claude 3 Opus', provider: 'Anthropic', status: 'active', context: '200k', cost: '$0.015/1k', lastUsed: '15 min ago' },
  { id: 'gpt-3.5-turbo', name: 'GPT-3.5 Turbo', provider: 'OpenAI', status: 'active', context: '16k', cost: '$0.0005/1k', lastUsed: '1 hour ago' },
  { id: 'llama-3-70b', name: 'Llama 3 70B', provider: 'Ollama', status: 'inactive', context: '8k', cost: 'Local', lastUsed: '2 days ago' },
  { id: 'mistral-large', name: 'Mistral Large', provider: 'Mistral', status: 'active', context: '32k', cost: '$0.004/1k', lastUsed: '30 min ago' },
  { id: 'gemini-pro', name: 'Gemini Pro', provider: 'Google', status: 'error', context: '32k', cost: '$0.00025/1k', lastUsed: 'Never' },
];

export function ModelsPage() {
  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState('all');
  const [sortColumn, setSortColumn] = useState<keyof typeof models[0] | null>(null);
  const [sortDirection, setSortDirection] = useState<'asc' | 'desc'>('asc');

  const filteredModels = models
    .filter((m) => m.name.toLowerCase().includes(search.toLowerCase()) || m.provider.toLowerCase().includes(search.toLowerCase()))
    .filter((m) => filter === 'all' || m.status === filter);

  const handleSort = (column: keyof typeof models[0]) => {
    if (sortColumn === column) {
      setSortDirection(sortDirection === 'asc' ? 'desc' : 'asc');
    } else {
      setSortColumn(column);
      setSortDirection('asc');
    }
  };

  const SortIcon = ({ column }: { column: keyof typeof models[0] }) => {
    if (sortColumn !== column) return <ChevronDown className="h-4 w-4 text-foreground-tertiary" />;
    return sortDirection === 'asc' ? <ChevronUp className="h-4 w-4 text-accent" /> : <ChevronDown className="h-4 w-4 text-accent" />;
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <div>
          <h1 className="page-title">Models</h1>
          <p className="page-description">Manage and configure AI models across all providers</p>
        </div>
        <Button>
          <Plus className="mr-2 h-4 w-4" />
          Add Model
        </Button>
      </div>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between pb-2">
          <CardTitle>Available Models</CardTitle>
          <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-foreground-tertiary" />
            <Input
              placeholder="Search models..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-64 pl-10"
              aria-label="Search models"
            />
          </div>
          <select
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            className="w-40 px-3 py-2 text-sm bg-semantic-bg-primary border border-border rounded-lg focus:outline-none focus:ring-2 focus:ring-accent/40"
            aria-label="Filter by status"
          >
            <option value="all">All</option>
            <option value="active">Active</option>
            <option value="inactive">Inactive</option>
            <option value="error">Error</option>
          </select>
          </div>
        </CardHeader>
        <CardContent className="pt-0">
          <div className="overflow-x-auto">
            <table className="data-table">
              <thead>
                <tr>
                  <th onClick={() => handleSort('name')} className="cursor-pointer select-none flex items-center gap-1">
                    Model <SortIcon column="name" />
                  </th>
                  <th onClick={() => handleSort('provider')} className="cursor-pointer select-none flex items-center gap-1">
                    Provider <SortIcon column="provider" />
                  </th>
                  <th>Status</th>
                  <th onClick={() => handleSort('context')} className="cursor-pointer select-none flex items-center gap-1">
                    Context <SortIcon column="context" />
                  </th>
                  <th onClick={() => handleSort('cost')} className="cursor-pointer select-none flex items-center gap-1">
                    Cost / 1k <SortIcon column="cost" />
                  </th>
                  <th onClick={() => handleSort('lastUsed')} className="cursor-pointer select-none flex items-center gap-1">
                    Last Used <SortIcon column="lastUsed" />
                  </th>
                  <th className="text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredModels.map((model) => (
                  <tr key={model.id}>
                    <td>
                      <div className="flex items-center gap-3">
                        <Database className="h-5 w-5 text-foreground-tertiary" />
                        <div>
                          <p className="font-medium text-foreground">{model.name}</p>
                          <p className="text-xs text-foreground-tertiary">{model.id}</p>
                        </div>
                      </div>
                    </td>
                    <td className="font-medium text-foreground">{model.provider}</td>
                    <td>
                      <Badge
                        variant={
                          model.status === 'active' ? 'success' :
                          model.status === 'inactive' ? 'default' :
                          'danger'
                        }
                        dot
                        size="sm"
                      >
                        {model.status}
                      </Badge>
                    </td>
                    <td className="font-mono text-sm text-foreground">{model.context}</td>
                    <td className="font-mono text-sm text-foreground">{model.cost}</td>
                    <td className="text-foreground-secondary">{model.lastUsed}</td>
                    <td>
                      <div className="flex items-center justify-end gap-1">
                        <Button variant="ghost" size="icon" aria-label="Edit model">
                          <Edit className="h-4 w-4" />
                        </Button>
                        <Button variant="ghost" size="icon" aria-label="Download model">
                          <Download className="h-4 w-4" />
                        </Button>
                        <Button variant="ghost" size="icon" aria-label="View on provider">
                          <ExternalLink className="h-4 w-4" />
                        </Button>
                        <Button variant="ghost" size="icon" aria-label="Delete model">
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

export default ModelsPage;