import { Card, CardContent, CardHeader, CardTitle } from '@/components/Card';
import { Button } from '@/components/Button';
import { Input } from '@/components/Input';
import { Badge } from '@/components/Badge';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/Tabs';
import {
  Search,
  Plus,
  Edit,
  Trash2,
  Copy,
  Download,
  Upload,
  User,
  Users,
  Globe,
  Palette,
  Layers,
  Zap,
  Shield,
} from 'lucide-react';
import { useState } from 'react';

const profiles = [
  { id: 'profile-1', name: 'Production', type: 'environment', status: 'active', models: 12, providers: 4, lastUsed: '2 min ago' },
  { id: 'profile-2', name: 'Development', type: 'environment', status: 'active', models: 8, providers: 3, lastUsed: '1 hour ago' },
  { id: 'profile-3', name: 'Staging', type: 'environment', status: 'inactive', models: 6, providers: 2, lastUsed: '2 days ago' },
  { id: 'profile-4', name: 'Testing', type: 'personal', status: 'active', models: 4, providers: 1, lastUsed: '30 min ago' },
  { id: 'profile-5', name: 'Demo', type: 'shared', status: 'active', models: 3, providers: 2, lastUsed: '5 hours ago' },
  { id: 'profile-6', name: 'Research', type: 'personal', status: 'inactive', models: 15, providers: 5, lastUsed: '1 week ago' },
];

export function ProfilesPage() {
  const [search, setSearch] = useState('');
  const [activeTab, setActiveTab] = useState('profiles');

  const filteredProfiles = profiles.filter((p) =>
    p.name.toLowerCase().includes(search.toLowerCase()) ||
    p.type.toLowerCase().includes(search.toLowerCase()) ||
    p.id.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <div>
          <h1 className="page-title">Profiles</h1>
          <p className="page-description">Manage configuration profiles for different environments</p>
        </div>
        <Button>
          <Plus className="mr-2 h-4 w-4" aria-hidden="true" />
          Create Profile
        </Button>
      </div>

      <Tabs value={activeTab} onValueChange={setActiveTab}>
        <TabsList className="grid w-full grid-cols-3">
          <TabsTrigger value="profiles"><User className="mr-2 h-4 w-4" /> Profiles</TabsTrigger>
          <TabsTrigger value="templates"><Copy className="mr-2 h-4 w-4" /> Templates</TabsTrigger>
          <TabsTrigger value="import-export"><Download className="mr-2 h-4 w-4" /> Import/Export</TabsTrigger>
        </TabsList>

        <TabsContent value="profiles" className="space-y-4">
          <div className="relative">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-foreground-tertiary" />
            <Input
              placeholder="Search profiles..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full max-w-md pl-10"
              aria-label="Search profiles"
            />
          </div>

          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            {filteredProfiles.map((profile) => (
              <Card key={profile.id} className="h-full transition-shadow hover:shadow-lg">
                <CardHeader className="flex flex-row items-start justify-between">
                  <div className="flex items-start gap-3">
                    <div className={`w-10 h-10 rounded-lg flex items-center justify-center ${
                      profile.type === 'environment' ? 'bg-accent/10 text-accent' :
                      profile.type === 'personal' ? 'bg-success/10 text-success' :
                      'bg-warning/10 text-warning'
                    }`}>
                      {profile.type === 'environment' ? <Globe className="h-5 w-5" /> :
                       profile.type === 'personal' ? <User className="h-5 w-5" /> :
                       <Users className="h-5 w-5" />}
                    </div>
                    <div>
                      <h3 className="font-semibold text-foreground">{profile.name}</h3>
                      <Badge variant="default" size="sm">{profile.type}</Badge>
                    </div>
                  </div>
                  <Badge
                    variant={profile.status === 'active' ? 'success' : 'default'}
                    dot
                    size="sm"
                  >
                    {profile.status}
                  </Badge>
                </CardHeader>
                <CardContent className="pt-0 space-y-3">
                  <div className="grid grid-cols-3 gap-4 text-center p-3 rounded-lg bg-semantic-bg-secondary">
                    <div>
                      <p className="font-semibold text-lg text-foreground">{profile.models}</p>
                      <p className="text-xs text-foreground-tertiary">Models</p>
                    </div>
                    <div>
                      <p className="font-semibold text-lg text-foreground">{profile.providers}</p>
                      <p className="text-xs text-foreground-tertiary">Providers</p>
                    </div>
                    <div>
                      <p className="font-semibold text-lg text-foreground">—</p>
                      <p className="text-xs text-foreground-tertiary">Endpoints</p>
                    </div>
                  </div>
                  <p className="text-sm text-foreground-tertiary">Last used: {profile.lastUsed}</p>
                  <div className="flex items-center gap-2 pt-2 border-t border-border">
                    <Button variant="outline" size="sm" className="flex-1" onClick={() => {}}>
                      <Edit className="mr-1 h-3 w-3" aria-hidden="true" />
                      Edit
                    </Button>
                    <Button variant="outline" size="sm" className="flex-1" onClick={() => {}}>
                      <Copy className="mr-1 h-3 w-3" aria-hidden="true" />
                      Duplicate
                    </Button>
                    <Button variant="ghost" size="sm" className="text-danger" onClick={() => {}}>
                      <Trash2 className="mr-1 h-3 w-3" aria-hidden="true" />
                      Delete
                    </Button>
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        </TabsContent>

        <TabsContent value="templates" className="space-y-4">
          <Card>
            <CardHeader><CardTitle>Profile Templates</CardTitle></CardHeader>
            <CardContent className="pt-0 space-y-4">
              {[
                { name: 'Minimal Setup', desc: 'Basic configuration for quick start', icon: Palette },
                { name: 'Full Stack', desc: 'Complete setup with all providers', icon: Layers },
                { name: 'Security Focused', desc: 'Enhanced security and audit settings', icon: Shield },
                { name: 'High Performance', desc: 'Optimized for throughput', icon: Zap },
              ].map((tmpl, i) => (
                <div key={i} className="flex items-center justify-between p-4 rounded-lg border border-border hover:bg-semantic-bg-secondary transition-colors">
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 rounded-lg bg-accent/10 flex items-center justify-center">
                      <tmpl.icon className="h-5 w-5 text-accent" />
                    </div>
                    <div>
                      <p className="font-medium">{tmpl.name}</p>
                      <p className="text-sm text-foreground-tertiary">{tmpl.desc}</p>
                    </div>
                  </div>
                  <Button variant="outline" size="sm">Use Template</Button>
                </div>
              ))}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="import-export" className="space-y-6">
          <div className="grid gap-6 md:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Upload className="h-5 w-5" />
                  Import Profile
                </CardTitle>
              </CardHeader>
              <CardContent className="pt-0">
                <p className="text-foreground-secondary mb-4">Upload a profile configuration file (JSON/YAML)</p>
                <div className="border-2 border-dashed border-border rounded-lg p-8 text-center">
                  <Upload className="h-12 w-12 mx-auto text-foreground-tertiary mb-4" />
                  <p className="text-foreground-secondary">Drag and drop or click to select</p>
                  <p className="text-xs text-foreground-tertiary mt-1">Supports .json, .yaml, .yml</p>
                </div>
                <Button className="w-full mt-4">Select File</Button>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Download className="h-5 w-5" />
                  Export Profiles
                </CardTitle>
              </CardHeader>
              <CardContent className="pt-0 space-y-4">
                <p className="text-foreground-secondary">Export your profiles for backup or sharing</p>
                <div className="space-y-2">
                  <label className="flex items-center gap-3 p-3 rounded-lg border border-border cursor-pointer hover:bg-semantic-bg-secondary">
                    <Input type="checkbox" className="w-4 h-4" />
                    <div>
                      <p className="font-medium">All Profiles</p>
                      <p className="text-sm text-foreground-tertiary">Export all 6 profiles</p>
                    </div>
                  </label>
                  <label className="flex items-center gap-3 p-3 rounded-lg border border-border cursor-pointer hover:bg-semantic-bg-secondary">
                    <Input type="checkbox" className="w-4 h-4" />
                    <div>
                      <p className="font-medium">Active Only</p>
                      <p className="text-sm text-foreground-tertiary">Export 4 active profiles</p>
                    </div>
                  </label>
                  <label className="flex items-center gap-3 p-3 rounded-lg border border-border cursor-pointer hover:bg-semantic-bg-secondary">
                    <Input type="checkbox" className="w-4 h-4" />
                    <div>
                      <p className="font-medium">Include Credentials</p>
                      <p className="text-sm text-foreground-tertiary">Warning: Includes sensitive data</p>
                    </div>
                  </label>
                </div>
                <div className="flex gap-2">
                  <Button variant="outline">
                    <Download className="mr-2 h-4 w-4" />
                    JSON
                  </Button>
                  <Button variant="outline">
                    <Download className="mr-2 h-4 w-4" />
                    YAML
                  </Button>
                </div>
              </CardContent>
            </Card>
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}

export default ProfilesPage;