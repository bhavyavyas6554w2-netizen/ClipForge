import { useEffect, useMemo, useRef, useState, type ChangeEvent } from 'react';
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ClipboardCheck,
  Copy,
  ExternalLink,
  Megaphone,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  Upload,
} from 'lucide-react';
import {
  CAMPAIGN_MARKETPLACES,
  CAMPAIGN_PLATFORM_OPTIONS,
  SAMPLE_SUBMISSION_RECORDS,
  createDefaultCampaign,
} from '../../data/presets';
import type {
  CampaignBrief,
  CampaignMarketplace,
  CampaignSubmissionRecord,
  ClipForgeConfig,
  DiscoveredCampaignItem,
} from '../../types/config';
import {
  looksLikeRawSecret,
  normalizeCampaignHashtags,
  normalizeCampaignMarketplace,
  normalizeStringList,
} from '../../utils/configSchema';
import {
  FieldLabel,
  PanelHeader,
  SliderField,
  StudioCard,
  ToggleSwitch,
} from '../ui/StudioControls';

const SUBMISSIONS_STORAGE_KEY = 'clipforge_campaign_submissions_v1';

function getSafeExternalUrl(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  try {
    const parsed = new URL(trimmed);
    return parsed.protocol === 'http:' || parsed.protocol === 'https:' ? parsed.href : null;
  } catch {
    return null;
  }
}

interface CampaignsPanelProps {
  config: ClipForgeConfig;
  onChange: (updater: (prev: ClipForgeConfig) => ClipForgeConfig) => void;
  onNotify?: (kind: 'success' | 'warning' | 'error', text: string) => void;
}

function TokenTextInput({
  id,
  value,
  placeholder,
  parse,
  format,
  onCommit,
}: {
  id: string;
  value: string[];
  placeholder: string;
  parse: (raw: string) => string[];
  format: (items: string[]) => string;
  onCommit: (next: string[]) => void;
}) {
  const [draft, setDraft] = useState('');
  const [focused, setFocused] = useState(false);

  return (
    <input
      id={id}
      type="text"
      value={focused ? draft : format(value)}
      placeholder={placeholder}
      onFocus={() => {
        setDraft(format(value));
        setFocused(true);
      }}
      onChange={(e) => {
        const nextText = e.target.value;
        setDraft(nextText);
        onCommit(parse(nextText));
      }}
      onBlur={() => {
        setFocused(false);
        onCommit(parse(draft));
      }}
      className="w-full rounded-full border border-border bg-accent px-3.5 py-1.5 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
    />
  );
}

function SourceUrlsTextarea({
  id,
  value,
  onCommit,
}: {
  id: string;
  value: string[];
  onCommit: (next: string[]) => void;
}) {
  const [draft, setDraft] = useState('');
  const [focused, setFocused] = useState(false);

  return (
    <textarea
      id={id}
      rows={3}
      value={focused ? draft : value.join('\n')}
      placeholder="https://www.youtube.com/@MrBeastGaming&#10;https://www.youtube.com/watch?v=..."
      onFocus={() => {
        setDraft(value.join('\n'));
        setFocused(true);
      }}
      onChange={(e) => {
        const nextText = e.target.value;
        setDraft(nextText);
        onCommit(normalizeStringList(nextText));
      }}
      onBlur={() => {
        setFocused(false);
        onCommit(normalizeStringList(draft));
      }}
      className="w-full rounded-2xl border border-border bg-accent px-3.5 py-2.5 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
    />
  );
}

function parseSubmissionsPayload(raw: unknown): CampaignSubmissionRecord[] {
  let items: unknown[] = [];
  if (Array.isArray(raw)) {
    items = raw;
  } else if (raw && typeof raw === 'object' && Array.isArray((raw as Record<string, unknown>).submissions)) {
    items = (raw as Record<string, unknown>).submissions as unknown[];
  } else {
    throw new Error('Expected a JSON array or {"submissions": [...]} object.');
  }

  return items
    .filter((entry): entry is Record<string, unknown> => Boolean(entry && typeof entry === 'object'))
    .map((entry, idx) => {
      const subUrl = String(entry.submission_page_url ?? '').trim();
      const pubUrl = String(entry.published_url ?? '').trim();
      const rawStatus = String(entry.status ?? 'ready_to_submit').trim().toLowerCase();
      return {
        submission_id: String(entry.submission_id ?? `sub_${idx + 1}`),
        clip_id: String(entry.clip_id ?? `clip_${idx + 1}`),
        campaign_id: String(entry.campaign_id ?? ''),
        campaign_name: String(entry.campaign_name ?? 'Campaign'),
        marketplace: normalizeCampaignMarketplace(entry.marketplace, subUrl),
        platform: String(entry.platform ?? 'youtube').toLowerCase(),
        published_url: pubUrl,
        remote_id: entry.remote_id ? String(entry.remote_id) : null,
        submission_page_url: subUrl,
        status: rawStatus === 'submitted' ? 'submitted' : 'ready_to_submit',
        compliance_score:
          typeof entry.compliance_score === 'number' ? Math.round(entry.compliance_score) : null,
        created_at: String(entry.created_at ?? ''),
      };
    });
}

export function CampaignsPanel({ config, onChange, onNotify }: CampaignsPanelProps) {
  const { campaigns } = config;
  const [expandedIdx, setExpandedIdx] = useState<number | null>(
    campaigns.active_campaigns.length > 0 ? 0 : null,
  );
  const [discovered, setDiscovered] = useState<DiscoveredCampaignItem[]>([]);
  const [discovering, setDiscovering] = useState(false);

  const [submissions, setSubmissions] = useState<CampaignSubmissionRecord[]>(() => {
    try {
      const saved = window.localStorage.getItem(SUBMISSIONS_STORAGE_KEY);
      if (saved) {
        return parseSubmissionsPayload(JSON.parse(saved));
      }
    } catch {
      // Ignore corrupt cached tracker state
    }
    return SAMPLE_SUBMISSION_RECORDS;
  });
  const [statusFilter, setStatusFilter] = useState<'all' | 'ready_to_submit' | 'submitted'>('all');
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [syncingTracker, setSyncingTracker] = useState(false);
  const submissionsFileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    try {
      window.localStorage.setItem(SUBMISSIONS_STORAGE_KEY, JSON.stringify(submissions));
    } catch {
      // Ignore storage quota issues
    }
  }, [submissions]);

  const updateCampaigns = (patch: Partial<typeof campaigns>) => {
    onChange((prev) => ({
      ...prev,
      campaigns: { ...prev.campaigns, ...patch },
    }));
  };

  const updateFilters = (patch: Partial<typeof campaigns.filters>) => {
    onChange((prev) => ({
      ...prev,
      campaigns: {
        ...prev.campaigns,
        filters: { ...prev.campaigns.filters, ...patch },
      },
    }));
  };

  const toggleFilterPlatform = (platformId: string) => {
    const current = campaigns.filters.allowed_platforms;
    const exists = current.includes(platformId);
    const next = exists ? current.filter((p) => p !== platformId) : [...current, platformId];
    updateFilters({ allowed_platforms: next });
  };

  const addCampaign = () => {
    const nextIdx = campaigns.active_campaigns.length + 1;
    const created = createDefaultCampaign(nextIdx);
    updateCampaigns({
      active_campaigns: [...campaigns.active_campaigns, created],
    });
    setExpandedIdx(campaigns.active_campaigns.length);
  };

  const updateCampaign = (idx: number, patch: Partial<CampaignBrief>) => {
    onChange((prev) => ({
      ...prev,
      campaigns: {
        ...prev.campaigns,
        active_campaigns: prev.campaigns.active_campaigns.map((c, i) =>
          i === idx ? { ...c, ...patch } : c,
        ),
      },
    }));
  };

  const removeCampaign = (idx: number) => {
    onChange((prev) => ({
      ...prev,
      campaigns: {
        ...prev.campaigns,
        active_campaigns: prev.campaigns.active_campaigns.filter((_, i) => i !== idx),
      },
    }));
    setExpandedIdx((cur) => (cur === idx ? null : cur !== null && cur > idx ? cur - 1 : cur));
  };

  const toggleCampaignPlatform = (idx: number, platformId: string) => {
    const camp = campaigns.active_campaigns[idx];
    if (!camp) return;
    const exists = camp.allowed_platforms.includes(platformId);
    const next = exists
      ? camp.allowed_platforms.filter((p) => p !== platformId)
      : [...camp.allowed_platforms, platformId];
    updateCampaign(idx, { allowed_platforms: next });
  };

  const handleDiscoverCampaigns = async () => {
    setDiscovering(true);
    try {
      const resp = await fetch('http://127.0.0.1:8765/api/campaigns/discover?dry_run=1');
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const payload = (await resp.json()) as { campaigns?: DiscoveredCampaignItem[] };
      const items = Array.isArray(payload.campaigns) ? payload.campaigns : [];
      setDiscovered(items);
      onNotify?.('success', `Discovered ${items.length} campaign opportunities via ClipForge API.`);
    } catch {
      const fallbackSamples: DiscoveredCampaignItem[] = [
        {
          id: 'whop_creator_clash_2026',
          title: 'Whop Content Rewards — Viral Gaming Clutches',
          marketplace: 'whop',
          cpm_usd: 3.5,
          budget_remaining_usd: 14500,
          platforms: ['youtube', 'instagram'],
          open_only: true,
          brief_text:
            'Clip high-energy gaming clutches, insane reactions, and funny voice-chat moments. Must show clear subtitles and no sponsor reads or gambling promos.',
          campaign_url: 'https://whop.com/content-rewards/viral-gaming-clutches/',
          opportunity_score: 66.9,
          source_urls: ['https://www.youtube.com/@MrBeastGaming'],
          required_hashtags: ['#gaming', '#shorts'],
          required_caption_prefix: '[Gaming Clip]',
          min_seconds: 15,
          max_seconds: 58,
          banned_keywords: ['sponsor', 'promo code', 'gambling'],
          watermark_text: 'ClipForge',
        },
        {
          id: 'vyro_podcast_insights_q4',
          title: 'Vyro Creator Insights & Founder Stories',
          marketplace: 'vyro',
          cpm_usd: 4.25,
          budget_remaining_usd: 8200,
          platforms: ['youtube', 'instagram', 'tiktok'],
          open_only: true,
          brief_text:
            'Extract sharp 20-50s storytelling hooks, mindset breakthroughs, and founder lessons. No political drama, no profanity, and keep subtitles centered.',
          campaign_url: 'https://app.vyro.io/campaigns/creator-insights-q4',
          opportunity_score: 65.19,
          source_urls: [],
          required_hashtags: ['#creator', '#podcast'],
          required_caption_prefix: '',
          min_seconds: 20,
          max_seconds: 55,
          banned_keywords: ['drama', 'politics', 'crypto scam'],
          watermark_text: '',
        },
      ];
      const allowedSet = new Set(campaigns.filters.allowed_platforms.map((p) => p.toLowerCase()));
      const filtered = fallbackSamples.filter(
        (c) =>
          c.cpm_usd >= campaigns.filters.min_cpm_usd &&
          c.budget_remaining_usd >= campaigns.filters.min_remaining_budget_usd &&
          (!campaigns.filters.open_only || c.open_only) &&
          (allowedSet.size === 0 || c.platforms.some((p) => allowedSet.has(p.toLowerCase()))),
      );
      setDiscovered(filtered);
      onNotify?.(
        'warning',
        `Loaded ${filtered.length} sample fixtures (start local API or run "python -m clipforge.cli campaigns-discover --json --dry-run" for live feeds).`,
      );
    } finally {
      setDiscovering(false);
    }
  };

  const addDiscoveredToActive = (item: DiscoveredCampaignItem) => {
    const exists = campaigns.active_campaigns.some(
      (c) => c.id.toLowerCase() === item.id.toLowerCase(),
    );
    if (exists) {
      onNotify?.('warning', `Campaign "${item.title}" is already in Active Campaigns.`);
      return;
    }
    const brief: CampaignBrief = {
      id: item.id,
      name: item.title,
      marketplace: normalizeCampaignMarketplace(item.marketplace, item.campaign_url),
      cpm_usd: item.cpm_usd,
      budget_remaining_usd: item.budget_remaining_usd,
      source_urls: item.source_urls ?? [],
      brief_text: item.brief_text,
      required_hashtags: item.required_hashtags ?? ['#shorts'],
      required_caption_prefix: item.required_caption_prefix ?? '',
      min_seconds: item.min_seconds ?? 15,
      max_seconds: item.max_seconds ?? 60,
      banned_keywords: item.banned_keywords ?? [],
      watermark_text: item.watermark_text ?? 'ClipForge',
      allowed_platforms: item.platforms.length > 0 ? item.platforms : ['youtube', 'instagram'],
      submission_page_url: item.campaign_url,
      enabled: true,
    };
    const nextIdx = campaigns.active_campaigns.length;
    updateCampaigns({
      active_campaigns: [...campaigns.active_campaigns, brief],
    });
    setExpandedIdx(nextIdx);
    onNotify?.('success', `Added "${item.title}" to Active Campaigns.`);
  };

  const handleCopyUrl = async (submissionId: string, url: string) => {
    try {
      await navigator.clipboard.writeText(url);
      setCopiedId(submissionId);
      window.setTimeout(() => {
        setCopiedId((cur) => (cur === submissionId ? null : cur));
      }, 1800);
    } catch {
      onNotify?.('error', 'Clipboard write failed.');
    }
  };

  const handleToggleSubmissionStatus = async (sub: CampaignSubmissionRecord) => {
    const nextStatus = sub.status === 'ready_to_submit' ? 'submitted' : 'ready_to_submit';
    setSubmissions((prev) =>
      prev.map((item) =>
        item.submission_id === sub.submission_id ? { ...item, status: nextStatus } : item,
      ),
    );
    try {
      await fetch('http://127.0.0.1:8765/api/campaigns/submissions/status', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ submission_id: sub.submission_id, status: nextStatus }),
      });
    } catch {
      // Offline mode: local tracker state still updates
    }
  };

  const handleImportSubmissions = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const parsed = parseSubmissionsPayload(JSON.parse(await file.text()));
      setSubmissions(parsed);
      onNotify?.('success', `Imported ${parsed.length} submission record(s).`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Invalid submissions JSON.';
      onNotify?.('error', `Submission import failed: ${msg}`);
    } finally {
      e.target.value = '';
    }
  };

  const handleSyncSubmissionsApi = async () => {
    setSyncingTracker(true);
    try {
      const resp = await fetch('http://127.0.0.1:8765/api/campaigns/submissions');
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const payload = (await resp.json()) as unknown;
      const parsed = parseSubmissionsPayload(payload);
      setSubmissions(parsed);
      onNotify?.(
        'success',
        `Synced ${parsed.length} submission record(s) from temp/campaign_submissions.json.`,
      );
    } catch {
      onNotify?.(
        'warning',
        'Local server not reachable. Import temp/campaign_submissions.json directly or start "python -m clipforge.cli analytics-serve".',
      );
    } finally {
      setSyncingTracker(false);
    }
  };

  const badDiscoveryEnv = looksLikeRawSecret(campaigns.discovery_api_key_env_var);
  const activeCount = campaigns.active_campaigns.filter((c) => c.enabled).length;
  const readyCount = submissions.filter((s) => s.status === 'ready_to_submit').length;

  const filteredSubmissions = useMemo(() => {
    if (statusFilter === 'all') return submissions;
    return submissions.filter((s) => s.status === statusFilter);
  }, [submissions, statusFilter]);

  return (
    <div className="space-y-5" data-testid="campaigns-panel">
      <input
        ref={submissionsFileRef}
        type="file"
        accept=".json,application/json"
        aria-label="Import campaign_submissions.json"
        data-testid="import-submissions-input"
        onChange={handleImportSubmissions}
        className="hidden"
      />

      <PanelHeader
        title="Campaigns"
        description="Pay-per-view workflow for Whop Content Rewards & Vyro with Pre-Upload Policy Judge and manual 1-click submission handoff."
        rightSlot={
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="rounded-full border border-border bg-accent px-3 py-1 font-mono text-[11px] tabular-nums text-[var(--cf-text-secondary)]">
              {campaigns.enabled ? `Active · ${activeCount} briefs` : 'Creator Mode'}
            </span>
            <ToggleSwitch
              id="campaigns-enabled"
              checked={campaigns.enabled}
              onChange={(enabled) => updateCampaigns({ enabled })}
              label="Enable Campaign Mode"
            />
          </div>
        }
      />

      {/* Card 1: Discovery & Compliance Filters */}
      <StudioCard
        title="Discovery & Compliance Filters"
        description="Configure opportunity filters, Policy Judge score threshold, and optional JSON/Apify feed endpoints."
      >
        <div className="space-y-5">
          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
            <SliderField
              id="campaigns-compliance-score"
              label="Policy Judge Min Score"
              value={campaigns.min_compliance_score}
              min={0}
              max={100}
              step={1}
              unit="/100"
              hint="Clips scoring below threshold or hitting banned keywords/duration bounds are blocked."
              onChange={(min_compliance_score) => updateCampaigns({ min_compliance_score })}
            />

            <div className="cf-recessed-surface flex items-center rounded-2xl px-4 py-3">
              <ToggleSwitch
                id="campaigns-filter-open"
                checked={campaigns.filters.open_only}
                onChange={(open_only) => updateFilters({ open_only })}
                label="Open Campaigns Only"
                description="Filter out closed, paused, or depleted-budget campaigns."
              />
            </div>

            <div>
              <FieldLabel htmlFor="campaigns-min-cpm" hint="USD per 1k views">
                Min CPM ($)
              </FieldLabel>
              <input
                id="campaigns-min-cpm"
                type="number"
                min={0}
                step={0.25}
                value={campaigns.filters.min_cpm_usd}
                onChange={(e) =>
                  updateFilters({ min_cpm_usd: Math.max(0, Number(e.target.value) || 0) })
                }
                className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs tabular-nums text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>

            <div>
              <FieldLabel htmlFor="campaigns-min-budget" hint="Remaining prize pool">
                Min Budget ($)
              </FieldLabel>
              <input
                id="campaigns-min-budget"
                type="number"
                min={0}
                step={50}
                value={campaigns.filters.min_remaining_budget_usd}
                onChange={(e) =>
                  updateFilters({
                    min_remaining_budget_usd: Math.max(0, Number(e.target.value) || 0),
                  })
                }
                className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs tabular-nums text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>
          </div>

          <div className="space-y-2">
            <FieldLabel hint="Discovery filter eligibility">Allowed Platforms</FieldLabel>
            <div className="flex flex-wrap gap-2">
              {CAMPAIGN_PLATFORM_OPTIONS.map((plat) => {
                const active = campaigns.filters.allowed_platforms.includes(plat.id);
                return (
                  <button
                    key={`filter-plat-${plat.id}`}
                    type="button"
                    data-testid={`campaign-filter-platform-${plat.id}`}
                    onClick={() => toggleFilterPlatform(plat.id)}
                    className={`inline-flex cursor-pointer items-center gap-2 rounded-full border px-3.5 py-1.5 text-xs font-medium transition-all ${
                      active
                        ? 'border-transparent bg-primary text-primary-foreground shadow-sm'
                        : 'border-border bg-accent text-[var(--cf-text-secondary)] hover:border-[var(--cf-outline-strong)] hover:text-foreground'
                    }`}
                  >
                    <span
                      className={`flex h-4 w-4 items-center justify-center rounded-full border ${
                        active
                          ? 'border-primary-foreground/30 bg-primary-foreground/15 text-primary-foreground'
                          : 'border-border bg-background text-transparent'
                      }`}
                    >
                      {active && <Check className="h-2.5 w-2.5" />}
                    </span>
                    {plat.label}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 border-t border-border pt-4 md:grid-cols-3">
            <div className="md:col-span-2">
              <FieldLabel htmlFor="campaigns-feed-url" hint="HTTP JSON or Apify dataset API">
                Discovery Feed URL
              </FieldLabel>
              <input
                id="campaigns-feed-url"
                type="text"
                value={campaigns.discovery_feed_url}
                placeholder="https://api.apify.com/v2/datasets/.../items?format=json"
                onChange={(e) => updateCampaigns({ discovery_feed_url: e.target.value })}
                className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>

            <div>
              <FieldLabel htmlFor="campaigns-api-env" hint="Env var NAME only">
                API Key Env Var
              </FieldLabel>
              <input
                id="campaigns-api-env"
                type="text"
                value={campaigns.discovery_api_key_env_var}
                placeholder="CAMPAIGN_DISCOVERY_API_KEY"
                onChange={(e) => updateCampaigns({ discovery_api_key_env_var: e.target.value })}
                className={`w-full rounded-full border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)] ${
                  badDiscoveryEnv ? 'border-foreground' : 'border-border'
                }`}
              />
              {badDiscoveryEnv && (
                <p className="mt-1.5 flex items-center gap-1.5 text-[11px] font-medium text-foreground">
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                  Use env var NAME only, never paste raw tokens.
                </p>
              )}
            </div>
          </div>

          <div className="cf-recessed-surface flex flex-wrap items-center justify-between gap-3 rounded-2xl px-4 py-3">
            <div className="flex items-start gap-2 text-xs text-muted-foreground">
              <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-foreground" />
              <span>
                CLI equivalent:{' '}
                <code className="font-mono text-foreground">
                  python -m clipforge.cli campaigns-discover --json --dry-run
                </code>
              </span>
            </div>
            <button
              type="button"
              data-testid="discover-campaigns-btn"
              onClick={handleDiscoverCampaigns}
              disabled={discovering}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-accent px-4 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)] disabled:opacity-50"
            >
              <Search className="h-3.5 w-3.5" />
              {discovering ? 'Scanning...' : 'Preview Discovery Ranking'}
            </button>
          </div>

          {discovered.length > 0 && (
            <div className="cf-recessed-surface space-y-2.5 rounded-2xl p-4">
              <div className="text-xs font-semibold text-foreground">
                Ranked Opportunities ({discovered.length})
              </div>
              <div className="space-y-2">
                {discovered.map((item) => (
                  <div
                    key={item.id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-border bg-accent/70 px-4 py-3"
                  >
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex flex-wrap items-center gap-2 text-xs font-semibold text-foreground">
                        <span className="rounded-full border border-border bg-background px-2 py-0.5 font-mono text-[10px] uppercase">
                          {item.marketplace}
                        </span>
                        <span className="truncate">{item.title}</span>
                        <span className="rounded-full border border-border bg-primary/10 px-2 py-0.5 font-mono text-[10px] text-foreground">
                          Score {item.opportunity_score}
                        </span>
                      </div>
                      <div className="text-[11px] text-muted-foreground">
                        ${item.cpm_usd.toFixed(2)} CPM · $
                        {item.budget_remaining_usd.toLocaleString()} budget left ·{' '}
                        {item.platforms.join(', ')}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => addDiscoveredToActive(item)}
                      className="inline-flex cursor-pointer items-center gap-1 rounded-full bg-primary px-3.5 py-1.5 text-[11px] font-semibold text-primary-foreground hover:opacity-90"
                    >
                      <Plus className="h-3.5 w-3.5" />
                      Add to Active
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </StudioCard>

      {/* Card 2: Active Campaign Brief Manager */}
      <StudioCard
        title="Active Campaign Briefs"
        description="Configure briefs, policy rules, required hashtags, banned words, duration bounds, source URLs, and manual submission URLs."
        badge={`${activeCount}/${campaigns.active_campaigns.length} active`}
        rightSlot={
          <button
            type="button"
            data-testid="add-campaign-btn"
            onClick={addCampaign}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-primary px-4 py-1.5 text-xs font-semibold text-primary-foreground shadow-[0_0_16px_rgba(255,255,255,0.16)] transition-opacity hover:opacity-90"
          >
            <Plus className="h-3.5 w-3.5" />
            Add Brief
          </button>
        }
      >
        {campaigns.active_campaigns.length === 0 ? (
          <div className="cf-recessed-surface rounded-2xl border border-dashed border-border p-6 text-center text-xs text-muted-foreground">
            No active campaign briefs saved yet. Click{' '}
            <strong className="text-foreground">+ Add Brief</strong> or preview discovered Whop /
            Vyro campaigns above.
          </div>
        ) : (
          <div className="space-y-3">
            {campaigns.active_campaigns.map((camp, idx) => {
              const isExpanded = expandedIdx === idx;
              return (
                <div
                  key={`${camp.id}-${idx}`}
                  data-testid={`campaign-card-${idx}`}
                  className={`rounded-2xl border p-4 transition-all ${
                    camp.enabled
                      ? 'border-border bg-accent/70'
                      : 'border-border/50 bg-accent/25 opacity-60'
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex min-w-0 items-center gap-3">
                      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-border bg-background text-foreground">
                        <Megaphone className="h-4 w-4" />
                      </div>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2 text-xs font-semibold text-foreground">
                          <span className="truncate">{camp.name || camp.id}</span>
                          <span className="rounded-full border border-border bg-background px-2 py-0.5 font-mono text-[10px] uppercase text-muted-foreground">
                            {camp.marketplace}
                          </span>
                        </div>
                        <div className="mt-0.5 text-[11px] text-muted-foreground">
                          ${camp.cpm_usd.toFixed(2)} CPM · $
                          {camp.budget_remaining_usd.toLocaleString()} budget · {camp.min_seconds}s–
                          {camp.max_seconds}s · {camp.allowed_platforms.join(', ') || 'no platforms'}
                        </div>
                      </div>
                    </div>

                    <div className="flex items-center gap-2">
                      <ToggleSwitch
                        id={`camp-enabled-${idx}`}
                        checked={camp.enabled}
                        onChange={(enabled) => updateCampaign(idx, { enabled })}
                        label=""
                      />
                      <button
                        type="button"
                        onClick={() => setExpandedIdx(isExpanded ? null : idx)}
                        className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-border bg-background px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
                      >
                        {isExpanded ? (
                          <>
                            <ChevronUp className="h-3.5 w-3.5" /> Hide
                          </>
                        ) : (
                          <>
                            <ChevronDown className="h-3.5 w-3.5" /> Edit Brief
                          </>
                        )}
                      </button>
                      <button
                        type="button"
                        aria-label={`Remove ${camp.name}`}
                        onClick={() => removeCampaign(idx)}
                        className="cursor-pointer rounded-full p-1.5 text-muted-foreground transition-colors hover:bg-background hover:text-foreground"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </div>

                  {isExpanded && (
                    <div className="mt-4 space-y-4 border-t border-border pt-4">
                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                        <div className="sm:col-span-2">
                          <FieldLabel htmlFor={`camp-name-${idx}`}>Campaign Name</FieldLabel>
                          <input
                            id={`camp-name-${idx}`}
                            type="text"
                            value={camp.name}
                            onChange={(e) => updateCampaign(idx, { name: e.target.value })}
                            className="w-full rounded-full border border-border bg-background/70 px-3.5 py-1.5 text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                          />
                        </div>
                        <div>
                          <FieldLabel htmlFor={`camp-id-${idx}`}>Campaign ID</FieldLabel>
                          <input
                            id={`camp-id-${idx}`}
                            type="text"
                            value={camp.id}
                            onChange={(e) => updateCampaign(idx, { id: e.target.value })}
                            className="w-full rounded-full border border-border bg-background/70 px-3.5 py-1.5 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                          />
                        </div>
                        <div>
                          <FieldLabel htmlFor={`camp-marketplace-${idx}`}>Marketplace</FieldLabel>
                          <select
                            id={`camp-marketplace-${idx}`}
                            value={camp.marketplace}
                            onChange={(e) =>
                              updateCampaign(idx, {
                                marketplace: e.target.value as CampaignMarketplace,
                              })
                            }
                            className="w-full cursor-pointer rounded-full border border-border bg-background/70 px-3.5 py-1.5 text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                          >
                            {CAMPAIGN_MARKETPLACES.map((mp) => (
                              <option key={mp.id} value={mp.id}>
                                {mp.label}
                              </option>
                            ))}
                          </select>
                        </div>

                        <div>
                          <FieldLabel htmlFor={`camp-cpm-${idx}`}>CPM ($)</FieldLabel>
                          <input
                            id={`camp-cpm-${idx}`}
                            type="number"
                            min={0}
                            step={0.25}
                            value={camp.cpm_usd}
                            onChange={(e) =>
                              updateCampaign(idx, {
                                cpm_usd: Math.max(0, Number(e.target.value) || 0),
                              })
                            }
                            className="w-full rounded-full border border-border bg-background/70 px-3.5 py-1.5 font-mono text-xs tabular-nums text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                          />
                        </div>
                        <div>
                          <FieldLabel htmlFor={`camp-budget-${idx}`}>Remaining Budget ($)</FieldLabel>
                          <input
                            id={`camp-budget-${idx}`}
                            type="number"
                            min={0}
                            step={100}
                            value={camp.budget_remaining_usd}
                            onChange={(e) =>
                              updateCampaign(idx, {
                                budget_remaining_usd: Math.max(0, Number(e.target.value) || 0),
                              })
                            }
                            className="w-full rounded-full border border-border bg-background/70 px-3.5 py-1.5 font-mono text-xs tabular-nums text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                          />
                        </div>
                        <div>
                          <FieldLabel htmlFor={`camp-min-sec-${idx}`}>Min Seconds</FieldLabel>
                          <input
                            id={`camp-min-sec-${idx}`}
                            type="number"
                            min={1}
                            max={180}
                            value={camp.min_seconds}
                            onChange={(e) =>
                              updateCampaign(idx, {
                                min_seconds: Math.max(1, Number(e.target.value) || 1),
                              })
                            }
                            className="w-full rounded-full border border-border bg-background/70 px-3.5 py-1.5 font-mono text-xs tabular-nums text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                          />
                        </div>
                        <div>
                          <FieldLabel htmlFor={`camp-max-sec-${idx}`}>Max Seconds</FieldLabel>
                          <input
                            id={`camp-max-sec-${idx}`}
                            type="number"
                            min={1}
                            max={300}
                            value={camp.max_seconds}
                            onChange={(e) =>
                              updateCampaign(idx, {
                                max_seconds: Math.max(1, Number(e.target.value) || 1),
                              })
                            }
                            className="w-full rounded-full border border-border bg-background/70 px-3.5 py-1.5 font-mono text-xs tabular-nums text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                          />
                        </div>
                      </div>

                      <div>
                        <FieldLabel
                          htmlFor={`camp-brief-${idx}`}
                          hint="Used by Moment Extractor & Policy Judge"
                        >
                          Campaign Brief &amp; Policy Rules
                        </FieldLabel>
                        <textarea
                          id={`camp-brief-${idx}`}
                          rows={3}
                          value={camp.brief_text}
                          placeholder="Paste campaign guidelines, required hooks, visual rules, and disallowed topics..."
                          onChange={(e) => updateCampaign(idx, { brief_text: e.target.value })}
                          className="w-full rounded-2xl border border-border bg-background/70 px-3.5 py-2.5 text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                        />
                      </div>

                      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                        <div>
                          <FieldLabel htmlFor={`camp-hashtags-${idx}`} hint="Comma or space separated">
                            Required Hashtags
                          </FieldLabel>
                          <TokenTextInput
                            id={`camp-hashtags-${idx}`}
                            value={camp.required_hashtags}
                            placeholder="#shorts, #gaming"
                            parse={normalizeCampaignHashtags}
                            format={(items) => items.join(', ')}
                            onCommit={(required_hashtags) =>
                              updateCampaign(idx, { required_hashtags })
                            }
                          />
                        </div>
                        <div>
                          <FieldLabel htmlFor={`camp-banned-${idx}`} hint="Comma separated">
                            Banned Keywords / Segments
                          </FieldLabel>
                          <TokenTextInput
                            id={`camp-banned-${idx}`}
                            value={camp.banned_keywords}
                            placeholder="sponsor, promo code, gambling"
                            parse={normalizeStringList}
                            format={(items) => items.join(', ')}
                            onCommit={(banned_keywords) => updateCampaign(idx, { banned_keywords })}
                          />
                        </div>
                        <div>
                          <FieldLabel htmlFor={`camp-prefix-${idx}`}>
                            Required Caption Prefix
                          </FieldLabel>
                          <input
                            id={`camp-prefix-${idx}`}
                            type="text"
                            value={camp.required_caption_prefix}
                            placeholder="[Sponsored Clip] or @brand"
                            onChange={(e) =>
                              updateCampaign(idx, { required_caption_prefix: e.target.value })
                            }
                            className="w-full rounded-full border border-border bg-background/70 px-3.5 py-1.5 text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                          />
                        </div>
                        <div>
                          <FieldLabel htmlFor={`camp-watermark-${idx}`}>
                            Campaign Watermark Text
                          </FieldLabel>
                          <input
                            id={`camp-watermark-${idx}`}
                            type="text"
                            value={camp.watermark_text}
                            placeholder="ClipForge"
                            onChange={(e) => updateCampaign(idx, { watermark_text: e.target.value })}
                            className="w-full rounded-full border border-border bg-background/70 px-3.5 py-1.5 text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                          />
                        </div>
                      </div>

                      <div className="space-y-2">
                        <FieldLabel hint="Only compliant platforms will receive auto-uploads">
                          Campaign Allowed Platforms
                        </FieldLabel>
                        <div className="flex flex-wrap gap-2">
                          {CAMPAIGN_PLATFORM_OPTIONS.map((plat) => {
                            const active = camp.allowed_platforms.includes(plat.id);
                            return (
                              <button
                                key={`camp-${idx}-plat-${plat.id}`}
                                type="button"
                                onClick={() => toggleCampaignPlatform(idx, plat.id)}
                                className={`inline-flex cursor-pointer items-center gap-1.5 rounded-full border px-3 py-1 text-[11px] font-medium transition-all ${
                                  active
                                    ? 'border-transparent bg-primary text-primary-foreground shadow-sm'
                                    : 'border-border bg-background/70 text-[var(--cf-text-secondary)] hover:text-foreground'
                                }`}
                              >
                                <span
                                  className={`flex h-3.5 w-3.5 items-center justify-center rounded-full border ${
                                    active
                                      ? 'border-primary-foreground/30 bg-primary-foreground/15 text-primary-foreground'
                                      : 'border-border bg-background'
                                  }`}
                                >
                                  {active && <Check className="h-2.5 w-2.5" />}
                                </span>
                                {plat.label}
                              </button>
                            );
                          })}
                        </div>
                      </div>

                      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                        <div>
                          <FieldLabel htmlFor={`camp-sources-${idx}`} hint="One URL per line">
                            Source Video / Channel URLs
                          </FieldLabel>
                          <SourceUrlsTextarea
                            id={`camp-sources-${idx}`}
                            value={camp.source_urls}
                            onCommit={(source_urls) => updateCampaign(idx, { source_urls })}
                          />
                        </div>
                        <div>
                          <FieldLabel htmlFor={`camp-submit-url-${idx}`} hint="Manual form link">
                            Submission Page URL
                          </FieldLabel>
                          <div className="flex items-center gap-2">
                            <input
                              id={`camp-submit-url-${idx}`}
                              type="text"
                              value={camp.submission_page_url}
                              placeholder="https://whop.com/content-rewards/..."
                              onChange={(e) =>
                                updateCampaign(idx, { submission_page_url: e.target.value })
                              }
                              className="w-full rounded-full border border-border bg-background/70 px-3.5 py-1.5 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                            />
                            {(() => {
                              const safeUrl = getSafeExternalUrl(camp.submission_page_url);
                              return safeUrl ? (
                                <a
                                  href={safeUrl}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  title="Open submission page"
                                  className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-border bg-background text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
                                >
                                  <ExternalLink className="h-3.5 w-3.5" />
                                </a>
                              ) : null;
                            })()}
                          </div>
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </StudioCard>

      {/* Card 3: Submission Tracker */}
      <StudioCard
        title="Submission Tracker"
        description="Ready-to-submit live clip URLs exported to temp/campaign_submissions.json after Policy Judge approval."
        badge={`${readyCount} ready · ${submissions.length} total`}
        rightSlot={
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => submissionsFileRef.current?.click()}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-accent px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
            >
              <Upload className="h-3.5 w-3.5" />
              Import JSON
            </button>
            <button
              type="button"
              onClick={handleSyncSubmissionsApi}
              disabled={syncingTracker}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-accent px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)] disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncingTracker ? 'animate-spin' : ''}`} />
              Sync Local API
            </button>
          </div>
        }
      >
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="cf-recessed-surface inline-flex items-center gap-1 rounded-full p-1">
              {(
                [
                  ['all', 'All'],
                  ['ready_to_submit', 'Ready to Submit'],
                  ['submitted', 'Submitted'],
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setStatusFilter(key)}
                  className={`cursor-pointer rounded-full px-3 py-1 text-[11px] font-medium transition-colors ${
                    statusFilter === key
                      ? 'bg-primary text-primary-foreground shadow-sm'
                      : 'text-[var(--cf-text-secondary)] hover:text-foreground'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            <button
              type="button"
              onClick={() => setSubmissions(SAMPLE_SUBMISSION_RECORDS)}
              className="cursor-pointer text-[11px] text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
            >
              Reset Sample Preview
            </button>
          </div>

          {filteredSubmissions.length === 0 ? (
            <div className="cf-recessed-surface rounded-2xl border border-dashed border-border p-6 text-center text-xs text-muted-foreground">
              No submission records match this filter. Upload a campaign clip or import{' '}
              <code className="font-mono text-foreground">temp/campaign_submissions.json</code>.
            </div>
          ) : (
            <div className="space-y-2.5">
              {filteredSubmissions.map((sub) => {
                const isCopied = copiedId === sub.submission_id;
                const isReady = sub.status === 'ready_to_submit';
                return (
                  <div
                    key={sub.submission_id}
                    data-testid={`submission-row-${sub.submission_id}`}
                    className="flex flex-col gap-3 rounded-2xl border border-border bg-accent/65 p-4 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex flex-wrap items-center gap-2 text-xs font-semibold text-foreground">
                        <span className="rounded-full border border-border bg-background px-2 py-0.5 font-mono text-[10px] uppercase">
                          {sub.marketplace}
                        </span>
                        <span className="truncate">{sub.campaign_name}</span>
                        <span className="rounded-full border border-border bg-background px-2 py-0.5 font-mono text-[10px] uppercase text-muted-foreground">
                          {sub.platform}
                        </span>
                        {sub.compliance_score != null && (
                          <span className="inline-flex items-center gap-1 rounded-full border border-border bg-background px-2 py-0.5 font-mono text-[10px] text-foreground">
                            <ShieldCheck className="h-3 w-3" />
                            {sub.compliance_score}/100
                          </span>
                        )}
                      </div>
                      <div className="truncate font-mono text-[11px] text-[var(--cf-text-secondary)]">
                        {sub.published_url}
                      </div>
                      <div className="text-[11px] text-muted-foreground">
                        Clip: <code className="font-mono text-foreground">{sub.clip_id}</code>
                        {sub.created_at ? ` · ${sub.created_at}` : ''}
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        data-testid={`copy-url-${sub.submission_id}`}
                        onClick={() => handleCopyUrl(sub.submission_id, sub.published_url)}
                        className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-background px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
                      >
                        {isCopied ? (
                          <>
                            <ClipboardCheck className="h-3.5 w-3.5" />
                            Copied!
                          </>
                        ) : (
                          <>
                            <Copy className="h-3.5 w-3.5" />
                            Copy URL
                          </>
                        )}
                      </button>

                      {(() => {
                        const safeSubUrl = getSafeExternalUrl(sub.submission_page_url);
                        return safeSubUrl ? (
                          <a
                            href={safeSubUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1.5 rounded-full bg-primary px-3.5 py-1.5 text-xs font-semibold text-primary-foreground transition-opacity hover:opacity-90"
                          >
                            <ExternalLink className="h-3.5 w-3.5" />
                            Submit Page
                          </a>
                        ) : null;
                      })()}

                      <button
                        type="button"
                        onClick={() => handleToggleSubmissionStatus(sub)}
                        className={`inline-flex cursor-pointer items-center gap-1 rounded-full border px-3 py-1.5 text-[11px] font-medium transition-colors ${
                          isReady
                            ? 'border-border bg-background text-[var(--cf-text-secondary)] hover:text-foreground'
                            : 'border-transparent bg-primary text-primary-foreground shadow-sm'
                        }`}
                      >
                        {isReady ? (
                          'Ready to Submit'
                        ) : (
                          <>
                            <CheckCircle2 className="h-3 w-3" />
                            Submitted
                          </>
                        )}
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </StudioCard>
    </div>
  );
}
