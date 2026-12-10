import { Card, CardContent, CardHeader, CardTitle } from '@/components/Card';
import { Button } from '@/components/Button';
import { Input } from '@/components/Input';
import { Badge } from '@/components/Badge';
import {
  Search,
  FileText,
  Folder,
  Download,
  Upload,
  Trash2,
  Edit,
  ExternalLink,
  ChevronDown,
  ChevronUp,
  Database,
  Server,
  Monitor,
} from 'lucide-react';
import { useState } from 'react';

const resources = [
  { id: 'res-001', name: 'model-config.json', type: 'config', size: '2.4 KB', modified: '2024-06-15 10:30', owner: 'john@example.com' },
  { id: 'res-002', name: 'deployment-prod.yaml', type: 'deployment', size: '1.8 KB', modified: '2024-06-14 15:45', owner: 'jane@example.com' },
  { id: 'res-003', name: 'prompt-templates', type: 'folder', size: '12 files', modified: '2024-06-13 09:20', owner: 'john@example.com' },
  { id: 'res-004', name: 'usage-report-june.pdf', type: 'report', size: '845 KB', modified: '2024-06-15 08:00', owner: 'system' },
  { id: 'res-005', name: 'api-docs.md', type: 'docs', size: '45.2 KB', modified: '2024-06-12 14:10', owner: 'jane@example.com' },
  { id: 'res-006', name: 'backup-2024-06-10.tar.gz', type: 'backup', size: '2.1 GB', modified: '2024-06-10 02:00', owner: 'system' },
  { id: 'res-007', name: 'custom-models', type: 'folder', size: '8 files', modified: '2024-06-11 11:30', owner: 'john@example.com' },
  { id: 'res-008', name: 'fine-tune-dataset.csv', type: 'dataset', size: '512 MB', modified: '2024-06-09 16:45', owner: 'jane@example.com' },
];

const typeOptions = ['All', 'config', 'deployment', 'folder', 'report', 'docs', 'backup', 'dataset'];

export function ResourcesPage() {
  const [search, setSearch] = useState('');
  const [typeFilter, setTypeFilter] = useState('All');
  const [sortColumn, setSortColumn] = useState<'name' | 'type' | 'size' | 'modified' | 'owner'>('modified');
  const [sortDirection, setSortDirection] = useState<'asc' | 'desc'>('desc');

  const filteredResources = resources
    .filter((r) =>
      r.name.toLowerCase().includes(search.toLowerCase()) ||
      r.type.toLowerCase().includes(search.toLowerCase()) ||
      r.owner.toLowerCase().includes(search.toLowerCase())
    )
    .filter((r) => typeFilter === 'All' || r.type === typeFilter)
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

  const getTypeIcon = (type: string) => {
    switch (type) {
      case 'folder': return <Folder className="h-5 w-5 text-warning" />;
      case 'config': return <Database className="h-5 w-5 text-accent" />;
      case 'deployment': return <Server className="h-5 w-5 text-success" />;
      case 'report': return <FileText className="h-5 w-5 text-info" />;
      case 'docs': return <FileText className="h-5 w-5 text-foreground-tertiary" />;
      case 'backup': return <Database className="h-5 w-5 text-warning" />;
      case 'dataset': return <Monitor className="h-5 w-5 text-accent" />;
      default: return <FileText className="h-5 w-5 text-foreground-tertiary" />;
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <div>
          <h1 className="page-title">Resources</h1>
          <p className="page-description">Manage files, configurations, and datasets</p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline">
            <Upload className="mr-2 h-4 w-4" aria-hidden="true" />
            Upload
          </Button>
          <Button>
            <Folder className="mr-2 h-4 w-4" aria-hidden="true" />
            New Folder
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
                placeholder="Search resources..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="pl-10"
                aria-label="Search resources"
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
                  <th onClick={() => handleSort('name')} className="cursor-pointer select-none flex items-center gap-1">
                    Name <SortIcon column="name" />
                  </th>
                  <th onClick={() => handleSort('type')} className="cursor-pointer select-none flex items-center gap-1">
                    Type <SortIcon column="type" />
                  </th>
                  <th onClick={() => handleSort('size')} className="cursor-pointer select-none flex items-center gap-1">
                    Size <SortIcon column="size" />
                  </th>
                  <th onClick={() => handleSort('modified')} className="cursor-pointer select-none flex items-center gap-1">
                    Modified <SortIcon column="modified" />
                  </th>
                  <th onClick={() => handleSort('owner')} className="cursor-pointer select-none flex items-center gap-1">
                    Owner <SortIcon column="owner" />
                  </th>
                  <th className="text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredResources.map((resource) => (
                  <tr key={resource.id}>
                    <td>
                      <div className="flex items-center gap-3">
                        {getTypeIcon(resource.type)}
                        <div>
                          <p className="font-medium text-foreground">{resource.name}</p>
                          <p className="text-xs text-foreground-tertiary">{resource.id}</p>
                        </div>
                      </div>
                    </td>
                    <td>
                      <Badge variant="default" size="sm">{resource.type}</Badge>
                    </td>
                    <td className="font-mono text-sm text-foreground">{resource.size}</td>
                    <td className="text-foreground-secondary">{resource.modified}</td>
                    <td>
                      <div className="flex items-center gap-2">
                        <span className="w-6 h-6 rounded-full bg-semantic-bg-secondary flex items-center justify-center">
                          {resource.owner === 'system' ? (
                            <Server className="h-3 w-3 text-foreground-tertiary" />
                          ) : (
                            <span className="text-xs font-medium">{resource.owner.split('@')[0].charAt(0).toUpperCase()}</span>
                          )}
                        </span>
                        <span className="text-sm text-foreground-secondary">{resource.owner}</span>
                      </div>
                    </td>
                    <td>
                      <div className="flex items-center justify-end gap-1">
                        <Button variant="ghost" size="icon" aria-label="Download">
                          <Download className="h-4 w-4" />
                        </Button>
                        <Button variant="ghost" size="icon" aria-label="Edit">
                          <Edit className="h-4 w-4" />
                        </Button>
                        <Button variant="ghost" size="icon" aria-label="View">
                          <ExternalLink className="h-4 w-4" />
                        </Button>
                        <Button variant="ghost" size="icon" aria-label="Delete">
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
              Showing {filteredResources.length} of {resources.length} resources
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

export default ResourcesPage;