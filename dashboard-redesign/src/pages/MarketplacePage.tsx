import { useCallback, useEffect, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/Card";
import { Button } from "@/components/Button";
import { Badge } from "@/components/Badge";
import {
  Download,
  Key,
  RefreshCw,
  Trash2,
  AlertCircle,
  ExternalLink,
} from "lucide-react";

const API_BASE =
  (import.meta.env.VITE_API_BASE as string | undefined) ??
  "http://127.0.0.1:8765";

type Plugin = {
  name: string;
  version: string;
  description: string;
  category: string;
  price_cents: number;
  is_subscription: boolean;
  trial_days: number | null;
  features: string[];
  is_trial: boolean;
};

type OwnedLicense = {
  plugin_name: string;
  license_key: string;
  type: string;
  trial: boolean;
  verified: boolean | null;
  verify_error: string | null;
  download_error: string | null;
  download_result: any | null;
};

export function MarketplacePage() {
  const [plugins, setPlugins] = useState<Plugin[]>([]);
  const [pluginsLoading, setPluginsLoading] = useState(true);
  const [pluginsError, setPluginsError] = useState<string | null>(null);
  const [purchasing, setPurchasing] = useState<string | null>(null);
  const [customerEmail, setCustomerEmail] = useState("");
  const [licenses, setLicenses] = useState<OwnedLicense[]>([]);
  const [activeTab, setActiveTab] = useState<"catalog" | "licenses">("catalog");

  const loadPlugins = useCallback(async () => {
    setPluginsLoading(true);
    setPluginsError(null);
    try {
      const res = await fetch(`${API_BASE}/api/marketplace/plugins`, {
        headers: { Accept: "application/json" },
      });
      if (!res.ok) throw new Error(`Catalog fetch failed: ${res.status}`);
      const data = (await res.json()) as Plugin[];
      setPlugins(data);
    } catch (err) {
      setPluginsError(
        err instanceof Error ? err.message : "Unknown error loading catalog",
      );
    } finally {
      setPluginsLoading(false);
    }
  }, []);

  useEffect(() => {
    loadPlugins();
  }, [loadPlugins]);

  const purchasePlugin = useCallback(
    async (plugin: Plugin) => {
      setPurchasing(plugin.name);
      try {
        const res = await fetch(`${API_BASE}/api/marketplace/purchase`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            plugin_name: plugin.name,
            customer_email: customerEmail || undefined,
          }),
        });
        const body = (await res.json()) as any;
        if (!res.ok) throw new Error(body?.detail || `Purchase failed: ${res.status}`);
        if (body.status === "issued") {
          setLicenses((prev) => [
            ...prev.filter((l) => l.plugin_name !== plugin.name),
            {
              plugin_name: plugin.name,
              license_key: body.license_key,
              type: body.type,
              trial: !!body.trial,
              verified: null,
              verify_error: null,
              download_error: null,
              download_result: null,
            },
          ]);
        } else if (body.checkout_session?.url) {
          window.open(body.checkout_session.url, "_blank");
        } else if (body.url) {
          window.open(body.url, "_blank");
        } else {
          throw new Error("Purchase completed but no license or checkout URL returned");
        }
      } catch (err) {
        alert(err instanceof Error ? err.message : "Purchase failed");
      } finally {
        setPurchasing(null);
      }
    },
    [customerEmail],
  );

  const verifyLicense = useCallback(
    async (license: OwnedLicense) => {
      setLicenses((prev) =>
        prev.map((l) =>
          l.plugin_name === license.plugin_name
            ? { ...l, verified: null, verify_error: null }
            : l,
        ),
      );
      try {
        const res = await fetch(`${API_BASE}/api/marketplace/license/verify`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            license_key: license.license_key,
            plugin_name: license.plugin_name,
          }),
        });
        const body = (await res.json()) as any;
        if (!res.ok) throw new Error(body?.detail || `Verify failed: ${res.status}`);
        setLicenses((prev) =>
          prev.map((l) =>
            l.plugin_name === license.plugin_name
              ? { ...l, verified: !!body.valid, verify_error: body.valid ? null : body.error }
              : l,
          ),
        );
      } catch (err) {
        setLicenses((prev) =>
          prev.map((l) =>
            l.plugin_name === license.plugin_name
              ? { ...l, verified: false, verify_error: err instanceof Error ? err.message : "Verify failed" }
              : l,
          ),
        );
      }
    },
    [],
  );

  const revokeLicense = useCallback(
    async (license: OwnedLicense) => {
      try {
        const res = await fetch(`${API_BASE}/api/marketplace/license/revoke`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ license_key: license.license_key }),
        });
        const body = (await res.json()) as any;
        if (!res.ok) throw new Error(body?.detail || `Revoke failed: ${res.status}`);
        setLicenses((prev) =>
          prev.filter((l) => l.license_key !== license.license_key),
        );
      } catch (err) {
        alert(err instanceof Error ? err.message : "Revoke failed");
      }
    },
    [],
  );

  const downloadPlugin = useCallback(
    async (license: OwnedLicense) => {
      setLicenses((prev) =>
        prev.map((l) =>
          l.plugin_name === license.plugin_name
            ? { ...l, download_error: null, download_result: null }
            : l,
        ),
      );
      try {
        const res = await fetch(
          `${API_BASE}/api/marketplace/plugins/${encodeURIComponent(license.plugin_name)}/download`,
          {
            headers: {
              Authorization: `Bearer ${license.license_key}`,
              Accept: "application/json",
            },
          },
        );
        const body = (await res.json()) as any;
        if (!res.ok) throw new Error(body?.detail || `Download failed: ${res.status}`);
        setLicenses((prev) =>
          prev.map((l) =>
            l.plugin_name === license.plugin_name
              ? { ...l, download_result: body }
              : l,
          ),
        );
      } catch (err) {
        setLicenses((prev) =>
          prev.map((l) =>
            l.plugin_name === license.plugin_name
              ? { ...l, download_error: err instanceof Error ? err.message : "Download failed" }
              : l,
          ),
        );
      }
    },
    [],
  );

  if (pluginsLoading) {
    return (
      <div className="space-y-6 p-4">
        <div className="flex items-center justify-between">
          <h1 className="page-title">Marketplace</h1>
          <p className="page-description">Browse, purchase, and manage your plugin licenses</p>
        </div>
        <div className="flex items-center gap-2 text-foreground-secondary">
          <RefreshCw className="h-4 w-4 animate-spin" />
          <span>Loading catalog…</span>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6 p-4">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="page-title">Marketplace</h1>
          <p className="page-description">
            Premium plugins, license management, and entitled downloads.
          </p>
        </div>
        <div className="flex items-end gap-2">
          <label className="text-sm text-foreground-secondary">Customer email</label>
          <input
            className="input"
            value={customerEmail}
            onChange={(e) => setCustomerEmail(e.target.value)}
            placeholder="you@example.com"
          />
        </div>
      </div>

      {pluginsError && (
        <Card className="border-destructive">
          <CardHeader className="flex flex-row items-center gap-2">
            <AlertCircle className="h-4 w-4 text-destructive" />
            <CardTitle>Catalog unavailable</CardTitle>
          </CardHeader>
          <CardContent>{pluginsError}</CardContent>
        </Card>
      )}

      <div className="grid gap-4">
        <div
          className={`flex items-center gap-2 border-b pb-2 ${
            activeTab === "catalog" ? "border-foreground" : "border-border"
          }`}
        >
          <button
            onClick={() => setActiveTab("catalog")}
            className={`text-sm font-medium transition-colors ${
              activeTab === "catalog"
                ? "text-foreground"
                : "text-foreground-secondary hover:text-foreground"
            }`}
          >
            Catalog ({plugins.length})
          </button>
          <button
            onClick={() => setActiveTab("licenses")}
            className={`text-sm font-medium transition-colors ${
              activeTab === "licenses"
                ? "text-foreground"
                : "text-foreground-secondary hover:text-foreground"
            }`}
          >
            My Licenses ({licenses.length})
          </button>
        </div>

        {activeTab === "catalog" ? (
          <div className="grid gap-4 md:grid-cols-3 lg:grid-cols-4">
            {plugins.map((plugin) => (
              <Card key={plugin.name} className="overflow-hidden flex flex-col">
                <CardHeader>
                  <div className="flex items-center justify-between">
                    <CardTitle className="text-sm">{plugin.name}</CardTitle>
                    <Badge variant="outline">
                      v{plugin.version}
                    </Badge>
                  </div>
                  <p className="text-xs text-foreground-secondary line-clamp-2">
                    {plugin.description}
                  </p>
                </CardHeader>
                <CardContent className="pt-0 flex-1">
                  <div className="space-y-2">
                    <div className="flex justify-between text-xs text-foreground-secondary">
                      <span>Category</span>
                      <span>{plugin.category}</span>
                    </div>
                    {plugin.trial_days && plugin.is_trial ? (
                      <div className="flex justify-between text-xs text-foreground-secondary">
                        <span>Trial</span>
                        <span>{plugin.trial_days} days</span>
                      </div>
                    ) : null}
                    {plugin.features.length > 0 ? (
                      <div className="flex gap-1 flex-wrap">
                        {plugin.features.slice(0, 4).map((f) => (
                          <Badge key={f} variant="outline" className="text-xs">
                            {f}
                          </Badge>
                        ))}
                      </div>
                    ) : null}
                  </div>
                </CardContent>
                <CardContent className="pt-0">
                  <div className="flex items-center justify-between">
                    <div className="text-lg font-mono font-bold">
                      {plugin.price_cents <= 0 ? "Free" : `$${(plugin.price_cents / 100).toFixed(2)}`}
                    </div>
                    {plugin.price_cents <= 0 ? (
                      <Button
                        onClick={() => purchasePlugin(plugin)}
                        disabled={purchasing === plugin.name}
                        className="h-8 px-3"
                      >
                        {purchasing === plugin.name ? "Issuing…" : "Install"}
                      </Button>
                    ) : (
                      <Button
                        onClick={() => purchasePlugin(plugin)}
                        disabled={purchasing === plugin.name}
                        className="h-8 px-3"
                      >
                        {purchasing === plugin.name ? "Processing…" : "Purchase"}
                      </Button>
                    )}
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        ) : (
          <div className="space-y-3">
            {licenses.length === 0 ? (
              <div className="text-center py-8 text-foreground-secondary">
                No licenses yet. Purchase a plugin from the catalog to get started.
              </div>
            ) : (
              <div className="grid gap-3">
                {licenses.map((license) => (
                  <Card key={license.license_key} className="overflow-hidden">
                    <CardHeader className="grid grid-cols-4 gap-2 items-center">
                      <CardTitle className="text-sm col-span-2 truncate">
                        {license.plugin_name}
                      </CardTitle>
                      <Badge
                        variant={
                          license.verified === true
                            ? "success"
                            : license.verified === false
                              ? "danger"
                              : "outline"
                        }
                        className="text-xs col-span-1"
                      >
                        {license.verified === true ? "Verified" : license.verified === false ? "Invalid" : "Pending"}
                      </Badge>
                      <Badge variant="outline" className="text-xs col-span-1">
                        {license.type}
                      </Badge>
                      {license.trial && (
                        <Badge variant="info" className="text-xs col-span-1">
                          Trial
                        </Badge>
                      )}
                    </CardHeader>
                    <CardContent className="pt-3 pb-2">
                      <div className="flex items-center gap-2 mb-3">
                        <Key className="h-4 w-4 text-foreground-secondary" />
                        <code className="text-xs font-mono text-foreground truncate flex-1">
                          {license.license_key}
                        </code>
                        <button
                          onClick={() => revokeLicense(license)}
                          className="p-1 text-foreground-secondary hover:text-destructive"
                          title="Revoke license"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                      <div className="flex gap-2">
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => verifyLicense(license)}
                          disabled={license.verified !== null}
                          className="flex-1"
                        >
                          {license.verified === null ? "Verify" : license.verified === true ? "Verified" : "Re-verify"}
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => downloadPlugin(license)}
                          className="flex-1"
                        >
                          <Download className="mr-1.5 h-3.5 w-3.5" />
                          Download
                        </Button>
                        {license.download_result && (
                          <Button variant="ghost" size="sm" className="h-8 p-1">
                            <ExternalLink className="h-3.5 w-3.5" />
                          </Button>
                        )}
                      </div>
                      {license.verify_error && (
                        <p className="text-xs text-destructive mt-2">
                          {license.verify_error}
                        </p>
                      )}
                      {license.download_error && (
                        <p className="text-xs text-destructive mt-2">
                          {license.download_error}
                        </p>
                      )}
                      {license.download_result && (
                        <div className="mt-2 p-2 rounded bg-semantic-bg-secondary text-xs text-foreground-secondary border border-border">
                          Download ready:{" "}
                          <code className="font-mono">
                            {typeof license.download_result === "string"
                              ? license.download_result
                              : JSON.stringify(license.download_result)}
                          </code>
                        </div>
                      )}
                    </CardContent>
                  </Card>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export default MarketplacePage;
