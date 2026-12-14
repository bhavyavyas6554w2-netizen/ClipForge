import { useState } from 'react';
import { Globe, Plus, RotateCcw, Trash2, Video } from 'lucide-react';
import { SOURCE_PLATFORM_OPTIONS, createDefaultConfig } from '../../data/presets';
import type { ChannelConfig, ClipForgeConfig, SourcePlatform } from '../../types/config';
import { FieldLabel, SliderField, StudioCard, ToggleSwitch } from '../ui/StudioControls';

interface ChannelsPanelProps {
  config: ClipForgeConfig;
  onChange: (updater: (prev: ClipForgeConfig) => ClipForgeConfig) => void;
}

export function ChannelsPanel({ config, onChange }: ChannelsPanelProps) {
  const [newPlatform, setNewPlatform] = useState<SourcePlatform>('youtube');
  const [newName, setNewName] = useState('');
  const [newChannelId, setNewChannelId] = useState('');
  const [newSourceUrl, setNewSourceUrl] = useState('');
  const [newHandle, setNewHandle] = useState('');

  const enabledCount = config.channels.filter((c) => c.enabled).length;

  const updateChannel = (index: number, patch: Partial<ChannelConfig>) => {
    onChange((prev) => ({
      ...prev,
      channels: prev.channels.map((ch, i) => (i === index ? { ...ch, ...patch } : ch)),
    }));
  };

  const removeChannel = (index: number) => {
    onChange((prev) => ({
      ...prev,
      channels: prev.channels.filter((_, i) => i !== index),
    }));
  };

  const addChannel = () => {
    const name = newName.trim();
    const channel_id = newChannelId.trim();
    const source_url = newSourceUrl.trim() || null;
    if (!name) return;
    if (newPlatform === 'youtube' && !channel_id) return;
    if (newPlatform !== 'youtube' && !channel_id && !source_url) return;
    const rawHandle = newHandle.trim();
    const handle = rawHandle ? (rawHandle.startsWith('@') ? rawHandle : `@${rawHandle}`) : null;
    onChange((prev) => ({
      ...prev,
      channels: [
        ...prev.channels,
        {
          name,
          channel_id,
          handle,
          enabled: true,
          platform: newPlatform,
          ...(source_url ? { source_url } : {}),
        },
      ],
    }));
    setNewName('');
    setNewChannelId('');
    setNewSourceUrl('');
    setNewHandle('');
  };

  const restoreDefaultChannels = () => {
    const defaults = createDefaultConfig();
    onChange((prev) => ({ ...prev, channels: defaults.channels }));
  };

  const activeAddMeta =
    SOURCE_PLATFORM_OPTIONS.find((p) => p.id === newPlatform) ?? SOURCE_PLATFORM_OPTIONS[0];
  const canAdd =
    Boolean(newName.trim()) &&
    (newPlatform === 'youtube'
      ? Boolean(newChannelId.trim())
      : Boolean(newChannelId.trim() || newSourceUrl.trim()));

  return (
    <div className="space-y-5">
      <StudioCard
        title="Monitored Video Source Channels"
        description="YouTube (zero-quota Atom RSS + yt-dlp) plus Kick, Twitch, and any yt-dlp-supported channel or VOD URL."
        badge={`${enabledCount}/${config.channels.length} enabled`}
        rightSlot={
          <button
            type="button"
            onClick={restoreDefaultChannels}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-border bg-muted px-3 py-1.5 text-xs font-medium text-slate-200 transition-colors hover:border-primary/50 hover:text-foreground"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Restore 8 Defaults
          </button>
        }
      >
        <div className="space-y-3">
          {config.channels.map((ch, idx) => {
            const plat = ch.platform ?? 'youtube';
            const isYouTube = plat === 'youtube';
            const badgeColor =
              plat === 'youtube'
                ? 'bg-red-500/15 text-red-400'
                : plat === 'kick'
                  ? 'bg-emerald-500/15 text-emerald-400'
                  : plat === 'twitch'
                    ? 'bg-purple-500/15 text-purple-400'
                    : 'bg-sky-500/15 text-sky-400';

            return (
              <div
                key={`${ch.channel_id || ch.source_url || ch.name}-${idx}`}
                data-testid={`channel-row-${idx}`}
                className={`grid grid-cols-1 gap-3 rounded-xl border p-3.5 transition-colors md:grid-cols-12 md:items-center ${
                  ch.enabled
                    ? 'border-border/90 bg-muted/55'
                    : 'border-border/40 bg-background/40 opacity-65'
                }`}
              >
                <div className="flex items-center gap-2.5 md:col-span-3">
                  <div
                    className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${badgeColor}`}
                  >
                    {isYouTube ? <Video className="h-4 w-4" /> : <Globe className="h-4 w-4" />}
                  </div>
                  <div className="min-w-0 flex-1">
                    <input
                      type="text"
                      aria-label={`Channel ${idx + 1} name`}
                      value={ch.name}
                      onChange={(e) => updateChannel(idx, { name: e.target.value })}
                      placeholder="Creator Name"
                      className="w-full rounded-md border border-border/70 bg-background/80 px-2.5 py-1.5 text-xs font-medium text-foreground outline-none focus:border-primary"
                    />
                  </div>
                </div>

                <div className="md:col-span-2">
                  <select
                    aria-label={`Channel ${idx + 1} platform`}
                    value={plat}
                    onChange={(e) =>
                      updateChannel(idx, { platform: e.target.value as SourcePlatform })
                    }
                    className="w-full rounded-md border border-border/70 bg-background/80 px-2 py-1.5 text-xs text-foreground outline-none focus:border-primary"
                  >
                    {SOURCE_PLATFORM_OPTIONS.map((opt) => (
                      <option key={opt.id} value={opt.id}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="md:col-span-3">
                  {isYouTube ? (
                    <input
                      type="text"
                      aria-label={`Channel ${idx + 1} ID`}
                      value={ch.channel_id}
                      onChange={(e) => updateChannel(idx, { channel_id: e.target.value })}
                      placeholder="UC..."
                      className="w-full rounded-md border border-border/70 bg-background/80 px-2.5 py-1.5 font-mono text-[11px] text-slate-200 outline-none focus:border-primary"
                    />
                  ) : (
                    <input
                      type="text"
                      aria-label={`Channel ${idx + 1} source URL`}
                      value={ch.source_url ?? ''}
                      onChange={(e) =>
                        updateChannel(idx, {
                          source_url: e.target.value.trim() === '' ? null : e.target.value,
                        })
                      }
                      placeholder={
                        SOURCE_PLATFORM_OPTIONS.find((p) => p.id === plat)?.urlPlaceholder ??
                        'Channel or VOD URL'
                      }
                      className="w-full rounded-md border border-border/70 bg-background/80 px-2.5 py-1.5 font-mono text-[11px] text-slate-200 outline-none focus:border-primary"
                    />
                  )}
                </div>

                <div className="md:col-span-2">
                  {isYouTube ? (
                    <input
                      type="text"
                      aria-label={`Channel ${idx + 1} handle`}
                      value={ch.handle ?? ''}
                      onChange={(e) =>
                        updateChannel(idx, {
                          handle: e.target.value.trim() === '' ? null : e.target.value,
                        })
                      }
                      placeholder="@handle"
                      className="w-full rounded-md border border-border/70 bg-background/80 px-2.5 py-1.5 text-xs text-slate-300 outline-none focus:border-primary"
                    />
                  ) : (
                    <input
                      type="text"
                      aria-label={`Channel ${idx + 1} slug`}
                      value={ch.channel_id}
                      onChange={(e) => updateChannel(idx, { channel_id: e.target.value })}
                      placeholder="slug (optional)"
                      className="w-full rounded-md border border-border/70 bg-background/80 px-2.5 py-1.5 font-mono text-[11px] text-slate-300 outline-none focus:border-primary"
                    />
                  )}
                </div>

                <div className="flex items-center justify-end gap-3 md:col-span-2">
                  <ToggleSwitch
                    id={`ch-enabled-${idx}`}
                    checked={ch.enabled}
                    onChange={(enabled) => updateChannel(idx, { enabled })}
                    label=""
                  />
                  <button
                    type="button"
                    onClick={() => removeChannel(idx)}
                    title={`Remove ${ch.name}`}
                    aria-label={`Remove ${ch.name}`}
                    className="cursor-pointer rounded-md p-1.5 text-muted-foreground transition-colors hover:bg-red-500/15 hover:text-red-400"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            );
          })}

          {/* Add channel row */}
          <div className="mt-4 rounded-xl border border-dashed border-border bg-background/40 p-4">
            <div className="mb-3 text-xs font-semibold text-slate-200">Add Video Source Channel</div>
            <div className="grid grid-cols-1 gap-3 md:grid-cols-12">
              <div className="md:col-span-2">
                <FieldLabel htmlFor="add-channel-platform">Platform</FieldLabel>
                <select
                  id="add-channel-platform"
                  value={newPlatform}
                  onChange={(e) => setNewPlatform(e.target.value as SourcePlatform)}
                  className="w-full rounded-lg border border-border bg-muted px-2.5 py-2 text-xs text-foreground outline-none focus:border-primary"
                >
                  {SOURCE_PLATFORM_OPTIONS.map((opt) => (
                    <option key={opt.id} value={opt.id}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>
              <div className="md:col-span-3">
                <FieldLabel htmlFor="add-channel-name">Display Name</FieldLabel>
                <input
                  id="add-channel-name"
                  type="text"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  placeholder="e.g. xQc"
                  className="w-full rounded-lg border border-border bg-muted px-3 py-2 text-xs text-foreground outline-none focus:border-primary"
                />
              </div>
              <div className="md:col-span-3">
                <FieldLabel htmlFor="add-channel-id">
                  {newPlatform === 'youtube' ? 'YouTube Channel ID' : 'Channel Slug / ID'}
                </FieldLabel>
                <input
                  id="add-channel-id"
                  type="text"
                  value={newChannelId}
                  onChange={(e) => setNewChannelId(e.target.value)}
                  placeholder={activeAddMeta.idPlaceholder}
                  className="w-full rounded-lg border border-border bg-muted px-3 py-2 font-mono text-xs text-foreground outline-none focus:border-primary"
                />
              </div>
              <div className="md:col-span-2">
                {newPlatform === 'youtube' ? (
                  <>
                    <FieldLabel htmlFor="add-channel-handle">Handle</FieldLabel>
                    <input
                      id="add-channel-handle"
                      type="text"
                      value={newHandle}
                      onChange={(e) => setNewHandle(e.target.value)}
                      placeholder="@handle"
                      className="w-full rounded-lg border border-border bg-muted px-3 py-2 text-xs text-foreground outline-none focus:border-primary"
                    />
                  </>
                ) : (
                  <>
                    <FieldLabel htmlFor="add-channel-url">Source URL</FieldLabel>
                    <input
                      id="add-channel-url"
                      type="text"
                      value={newSourceUrl}
                      onChange={(e) => setNewSourceUrl(e.target.value)}
                      placeholder={activeAddMeta.urlPlaceholder}
                      className="w-full rounded-lg border border-border bg-muted px-3 py-2 font-mono text-xs text-foreground outline-none focus:border-primary"
                    />
                  </>
                )}
              </div>
              <div className="flex items-end md:col-span-2">
                <button
                  type="button"
                  data-testid="add-channel-btn"
                  onClick={addChannel}
                  disabled={!canAdd}
                  className="inline-flex w-full cursor-pointer items-center justify-center gap-1.5 rounded-lg bg-primary px-3 py-2 text-xs font-semibold text-primary-foreground transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <Plus className="h-3.5 w-3.5" />
                  Add
                </button>
              </div>
            </div>
          </div>
        </div>
      </StudioCard>

      <StudioCard
        title="24h RSS Scanner Rules"
        description="Controls lookback window, RSS entries per feed, Shorts inclusion, and smart English audio filtering."
        badge={config.scanner.english_only ? 'English + AI Dubs' : 'All Languages'}
      >
        <div className="space-y-5">
          <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
            <SliderField
              id="scanner-lookback"
              label="Lookback Window"
              value={config.scanner.lookback_hours}
              min={1}
              max={72}
              unit="h"
              onChange={(lookback_hours) =>
                onChange((prev) => ({ ...prev, scanner: { ...prev.scanner, lookback_hours } }))
              }
            />
            <SliderField
              id="scanner-rss-entries"
              label="Max RSS Entries / Channel"
              value={config.scanner.max_rss_entries}
              min={1}
              max={30}
              onChange={(max_rss_entries) =>
                onChange((prev) => ({ ...prev, scanner: { ...prev.scanner, max_rss_entries } }))
              }
            />
            <SliderField
              id="scanner-timeout"
              label="Request Timeout"
              value={config.scanner.request_timeout_seconds}
              min={5}
              max={60}
              unit="s"
              onChange={(request_timeout_seconds) =>
                onChange((prev) => ({
                  ...prev,
                  scanner: { ...prev.scanner, request_timeout_seconds },
                }))
              }
            />
            <div className="flex items-center rounded-xl border border-border/70 bg-muted/40 px-4 py-3">
              <ToggleSwitch
                id="scanner-include-shorts"
                checked={config.scanner.include_shorts}
                onChange={(include_shorts) =>
                  onChange((prev) => ({ ...prev, scanner: { ...prev.scanner, include_shorts } }))
                }
                label="Include YouTube Shorts"
                description="Scan /shorts uploads alongside standard videos & ended VODs."
              />
            </div>
          </div>

          <div className="space-y-3 rounded-xl border border-border/70 bg-muted/30 p-4">
            <ToggleSwitch
              id="scanner-english-only"
              checked={config.scanner.english_only}
              onChange={(english_only) =>
                onChange((prev) => ({ ...prev, scanner: { ...prev.scanner, english_only } }))
              }
              label="English-Only Filter (Supports YouTube AI-Dubbed English)"
              description="Non-English videos are skipped unless an English AI-dubbed audio track is available in yt-dlp formats."
            />

            <div className="border-l-2 border-border/80 pl-4">
              <div className="rounded-lg border border-border/60 bg-background/45 px-3.5 py-2.5">
                <ToggleSwitch
                  id="scanner-allow-unknown-language"
                  checked={config.scanner.allow_unknown_language}
                  disabled={!config.scanner.english_only}
                  onChange={(allow_unknown_language) =>
                    onChange((prev) => ({
                      ...prev,
                      scanner: { ...prev.scanner, allow_unknown_language },
                    }))
                  }
                  label="Allow Unknown Language Videos"
                  description="Keep videos if YouTube metadata has no language tags at all instead of false-skipping."
                />
              </div>
            </div>
          </div>
        </div>
      </StudioCard>
    </div>
  );
}
