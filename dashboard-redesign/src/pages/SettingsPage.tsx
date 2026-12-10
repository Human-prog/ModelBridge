import { Card, CardContent, CardHeader, CardTitle } from '@/components/Card';
import { Button } from '@/components/Button';
import { Input } from '@/components/Input';
import { Badge } from '@/components/Badge';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/Tabs';
import {
  Settings,
  User,
  Bell,
  Shield,
  Key,
  Palette,
  Globe,
  Database,
  Save,
  Loader2,
} from 'lucide-react';
import { useState } from 'react';

export function SettingsPage() {
  const [activeTab, setActiveTab] = useState('general');
  const [saving, setSaving] = useState(false);

  const handleSave = async () => {
    setSaving(true);
    await new Promise((r) => setTimeout(r, 1000));
    setSaving(false);
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="page-title">Settings</h1>
          <p className="page-description">Configure your ModelBridge preferences</p>
        </div>
        <Button onClick={handleSave} disabled={saving}>
          <Save className="mr-2 h-4 w-4" aria-hidden="true" />
          {saving ? (
            <>
              <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden="true" />
              Saving...
            </>
          ) : (
            'Save Changes'
          )}
        </Button>
      </div>

      <Tabs value={activeTab} onValueChange={setActiveTab} className="w-full">
        <TabsList className="grid w-full grid-cols-7">
          <TabsTrigger value="general"><Settings className="mr-2 h-4 w-4" /> General</TabsTrigger>
          <TabsTrigger value="appearance"><Palette className="mr-2 h-4 w-4" /> Appearance</TabsTrigger>
          <TabsTrigger value="notifications"><Bell className="mr-2 h-4 w-4" /> Notifications</TabsTrigger>
          <TabsTrigger value="security"><Shield className="mr-2 h-4 w-4" /> Security</TabsTrigger>
          <TabsTrigger value="api"><Key className="mr-2 h-4 w-4" /> API Keys</TabsTrigger>
          <TabsTrigger value="integrations"><Database className="mr-2 h-4 w-4" /> Integrations</TabsTrigger>
          <TabsTrigger value="advanced"><Globe className="mr-2 h-4 w-4" /> Advanced</TabsTrigger>
        </TabsList>

        <TabsContent value="general" className="space-y-6">
          <Card>
            <CardHeader><CardTitle>Profile Information</CardTitle></CardHeader>
            <CardContent className="pt-0 space-y-4">
              <div className="grid gap-4 md:grid-cols-2">
                <div>
                  <label className="form-label">Full Name</label>
                  <Input defaultValue="John Doe" />
                </div>
                <div>
                  <label className="form-label">Email</label>
                  <Input type="email" defaultValue="john@example.com" />
                </div>
              </div>
              <div>
                <label className="form-label">Bio</label>
                <textarea className="form-input min-h-[100px] resize-none" defaultValue="AI researcher and developer passionate about building the future of human-AI collaboration." />
              </div>
              <div className="flex items-center gap-4">
                <div className="w-20 h-20 rounded-full bg-accent/10 flex items-center justify-center">
                  <User className="h-10 w-10 text-accent" />
                </div>
                <Button variant="outline">Change Avatar</Button>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle>Preferences</CardTitle></CardHeader>
            <CardContent className="pt-0 space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <p className="font-medium">Compact Mode</p>
                  <p className="text-sm text-foreground-tertiary">Reduce spacing for denser UI</p>
                </div>
                <Input type="checkbox" defaultChecked className="w-5 h-5" />
              </div>
              <div className="flex items-center justify-between">
                <div>
                  <p className="font-medium">Auto-save Drafts</p>
                  <p className="text-sm text-foreground-tertiary">Automatically save work in progress</p>
                </div>
                <Input type="checkbox" defaultChecked className="w-5 h-5" />
              </div>
              <div className="flex items-center justify-between">
                <div>
                  <p className="font-medium">Telemetry</p>
                  <p className="text-sm text-foreground-tertiary">Send anonymous usage data</p>
                </div>
                <Input type="checkbox" className="w-5 h-5" />
              </div>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="appearance" className="space-y-6">
          <Card>
            <CardHeader><CardTitle>Theme</CardTitle></CardHeader>
            <CardContent className="pt-0">
              <div className="grid gap-4 sm:grid-cols-3">
                {['light', 'dark', 'system'].map((theme) => (
                  <Button
                    key={theme}
                    variant="outline"
                    className="h-24 flex flex-col items-center gap-2 p-4"
                    onClick={() => {}}
                  >
                    <div className={`w-12 h-12 rounded-lg border-2 ${
                      theme === 'light' ? 'bg-white border-gray-200' :
                      theme === 'dark' ? 'bg-gray-900 border-gray-700' :
                      'bg-gradient-to-r from-white to-gray-900 border-gray-300'
                    }`} />
                    <span className="capitalize">{theme}</span>
                  </Button>
                ))}
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle>Density</CardTitle></CardHeader>
            <CardContent className="pt-0">
              <div className="grid gap-4 sm:grid-cols-3">
                {['comfortable', 'normal', 'compact'].map((density) => (
                  <Button
                    key={density}
                    variant="outline"
                    className="h-24 flex flex-col items-center gap-2 p-4"
                    onClick={() => {}}
                  >
                    <div className={`w-12 h-12 rounded-lg border-2 bg-gray-100 dark:bg-gray-800 flex items-center justify-center p-2 ${
                      density === 'comfortable' ? 'space-y-2' :
                      density === 'normal' ? 'space-y-1' :
                      'space-y-0.5'
                    }`}>
                      <div className="h-2 w-full bg-gray-300 dark:bg-gray-600 rounded" />
                      <div className="h-2 w-3/4 bg-gray-300 dark:bg-gray-600 rounded" />
                      <div className="h-2 w-1/2 bg-gray-300 dark:bg-gray-600 rounded" />
                    </div>
                    <span className="capitalize">{density}</span>
                  </Button>
                ))}
              </div>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="notifications" className="space-y-6">
          <Card>
            <CardHeader><CardTitle>Notification Preferences</CardTitle></CardHeader>
            <CardContent className="pt-0 space-y-4">
              {[
                { label: 'Email Notifications', desc: 'Receive email updates about your account', enabled: true },
                { label: 'Push Notifications', desc: 'Get browser push notifications', enabled: true },
                { label: 'Weekly Digest', desc: 'Weekly summary of your usage', enabled: false },
                { label: 'Security Alerts', desc: 'Critical security notifications', enabled: true },
                { label: 'Product Updates', desc: 'New features and announcements', enabled: false },
                { label: 'Billing Reminders', desc: 'Upcoming payment notifications', enabled: true },
              ].map((notif, i) => (
                <div key={i} className="flex items-center justify-between">
                  <div>
                    <p className="font-medium">{notif.label}</p>
                    <p className="text-sm text-foreground-tertiary">{notif.desc}</p>
                  </div>
                  <Input type="checkbox" defaultChecked={notif.enabled} className="w-5 h-5" />
                </div>
              ))}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="security" className="space-y-6">
          <Card>
            <CardHeader><CardTitle>Two-Factor Authentication</CardTitle></CardHeader>
            <CardContent className="pt-0">
              <div className="flex items-center justify-between">
                <div>
                  <p className="font-medium">Authenticator App</p>
                  <p className="text-sm text-foreground-tertiary">Use an authenticator app for 2FA</p>
                </div>
                <Badge variant="success" dot>Enabled</Badge>
              </div>
              <div className="mt-4 flex gap-2">
                <Button variant="outline">Configure</Button>
                <Button variant="outline">Backup Codes</Button>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle>Session Management</CardTitle></CardHeader>
            <CardContent className="pt-0 space-y-4">
              <div className="flex items-center justify-between p-4 rounded-lg border border-border">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-full bg-accent/10 flex items-center justify-center">
                    <Database className="h-5 w-5 text-accent" />
                  </div>
                  <div>
                    <p className="font-medium">Current Session</p>
                    <p className="text-sm text-foreground-tertiary">Chrome on Windows • Active now</p>
                  </div>
                </div>
                <Badge variant="success" dot size="sm">Current</Badge>
              </div>
              <Button variant="outline" className="w-full">Revoke All Other Sessions</Button>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="api" className="space-y-6">
          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <CardTitle>API Keys</CardTitle>
              <Button><Key className="mr-2 h-4 w-4" /> Create New Key</Button>
            </CardHeader>
            <CardContent className="pt-0">
              <div className="overflow-x-auto">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Name</th>
                      <th>Key</th>
                      <th>Permissions</th>
                      <th>Last Used</th>
                      <th>Expires</th>
                      <th className="text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>Production API</td>
                      <td><code className="text-sm">mb_live_••••••••••••••••</code></td>
                      <td><Badge variant="default" size="sm">Full Access</Badge></td>
                      <td>2 min ago</td>
                      <td>Never</td>
                      <td><Button variant="ghost" size="icon">Revoke</Button></td>
                    </tr>
                    <tr>
                      <td>Development</td>
                      <td><code className="text-sm">mb_dev_••••••••••••••••</code></td>
                      <td><Badge variant="default" size="sm">Read Only</Badge></td>
                      <td>1 day ago</td>
                      <td>30 days</td>
                      <td><Button variant="ghost" size="icon">Revoke</Button></td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="integrations" className="space-y-6">
          <Card>
            <CardHeader><CardTitle>Connected Services</CardTitle></CardHeader>
            <CardContent className="pt-0 space-y-4">
              {[
                { name: 'GitHub', status: 'connected', desc: 'Repositories and Actions' },
                { name: 'GitLab', status: 'disconnected', desc: 'Not connected' },
                { name: 'Slack', status: 'connected', desc: 'Notifications enabled' },
                { name: 'Discord', status: 'disconnected', desc: 'Not connected' },
                { name: 'Jira', status: 'connected', desc: 'Issue tracking linked' },
                { name: 'Linear', status: 'disconnected', desc: 'Not connected' },
              ].map((svc, i) => (
                <div key={i} className="flex items-center justify-between p-4 rounded-lg border border-border">
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 rounded-lg bg-semantic-bg-secondary flex items-center justify-center">
                      <Database className="h-5 w-5 text-foreground-tertiary" />
                    </div>
                    <div>
                      <p className="font-medium">{svc.name}</p>
                      <p className="text-sm text-foreground-tertiary">{svc.desc}</p>
                    </div>
                  </div>
                  <Button variant={svc.status === 'connected' ? 'outline' : 'primary'} size="sm">
                    {svc.status === 'connected' ? 'Disconnect' : 'Connect'}
                  </Button>
                </div>
              ))}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="advanced" className="space-y-6">
          <Card className="border-destructive/20">
            <CardHeader className="flex flex-row items-center justify-between">
              <CardTitle className="text-destructive">Danger Zone</CardTitle>
            </CardHeader>
            <CardContent className="pt-0 space-y-4">
              <div className="flex items-center justify-between p-4 rounded-lg border border-destructive/20 bg-destructive/5">
                <div>
                  <p className="font-medium text-destructive">Delete Account</p>
                  <p className="text-sm text-foreground-tertiary">Permanently delete your account and all data</p>
                </div>
                <Button variant="destructive">Delete Account</Button>
              </div>
              <div className="flex items-center justify-between p-4 rounded-lg border border-border">
                <div>
                  <p className="font-medium">Export Data</p>
                  <p className="text-sm text-foreground-tertiary">Download all your data in JSON format</p>
                </div>
                <Button variant="outline">Export Data</Button>
              </div>
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  );
}

export default SettingsPage;