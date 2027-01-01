import { useMemo, useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import {
  AlertTriangle,
  Bell,
  CalendarClock,
  Check,
  ChevronDown,
  ChevronUp,
  Clock,
  Plug,
  Plus,
  Share2,
  ShieldAlert,
  Trash2,
} from 'lucide-react';
import {
  COMMON_TIMEZONES,
  PLATFORM_OPTIONS,
  createDefaultCustomPlatform,
} from '../../data/presets';
import type {
  ClipForgeConfig,
  CustomPlatformConfig,
  SocialPlatform,
  YouTubePrivacyStatus,
} from '../../types/config';
import { computeDailyUploadSlotsPreview, looksLikeRawSecret } from '../../utils/configSchema';
import { SOFT_LAYOUT_SPRING, TACTILE_PRESS_SPRING } from '../../utils/motion';
import { CircularSelectButton } from '../ui/CircularSelectButton';
import { RollingNumber, TactileButton } from '../ui/MotionPrimitives';
import { SegmentedControl } from '../ui/SegmentedControl';
import { StudioSelect } from '../ui/StudioSelect';
import {
  FieldLabel,
  PanelHeader,
  SliderField,
  StudioCard,
  ToggleSwitch,
} from '../ui/StudioControls';

interface SchedulePanelProps {
  config: ClipForgeConfig;
  onChange: (updater: (prev: ClipForgeConfig) => ClipForgeConfig) => void;
}

export function SchedulePanel({ config, onChange }: SchedulePanelProps) {
  const { schedule, uploader } = config;
  const customPlatforms = config.custom_platforms ?? [];
  const [expandedCustomIdx, setExpandedCustomIdx] = useState<number | null>(null);
  const prefersReduced = useReducedMotion();

  const addCustomPlatform = () => {
    const usedIds = new Set(customPlatforms.map((cp) => cp.id));
    let nextNum = 1;
    while (usedIds.has(`custom_${nextNum}`)) {
      nextNum += 1;
    }
    const created = createDefaultCustomPlatform(nextNum);
    onChange((prev) => ({
      ...prev,
      custom_platforms: [...(prev.custom_platforms ?? []), created],
    }));
    setExpandedCustomIdx(customPlatforms.length);
  };

  const updateCustomPlatform = (idx: number, patch: Partial<CustomPlatformConfig>) => {
    onChange((prev) => ({
      ...prev,
      custom_platforms: (prev.custom_platforms ?? []).map((cp, i) =>
        i === idx ? { ...cp, ...patch } : cp,
      ),
    }));
  };

  const removeCustomPlatform = (idx: number) => {
    onChange((prev) => ({
      ...prev,
      custom_platforms: (prev.custom_platforms ?? []).filter((_, i) => i !== idx),
    }));
    setExpandedCustomIdx((cur) => (cur === idx ? null : cur !== null && cur > idx ? cur - 1 : cur));
  };

  const updateSchedule = (patch: Partial<typeof schedule>) => {
    onChange((prev) => ({
      ...prev,
      schedule: { ...prev.schedule, ...patch },
    }));
  };

  const updateUploader = (patch: Partial<typeof uploader>) => {
    onChange((prev) => ({
      ...prev,
      uploader: { ...prev.uploader, ...patch },
    }));
  };

  const togglePlatform = (platform: SocialPlatform) => {
    onChange((prev) => {
      const exists = prev.schedule.platforms.includes(platform);
      const next = exists
        ? prev.schedule.platforms.filter((p) => p !== platform)
        : [...prev.schedule.platforms, platform];
      return {
        ...prev,
        schedule: { ...prev.schedule, platforms: next },
      };
    });
  };

  const dailySlots = useMemo(
    () =>
      computeDailyUploadSlotsPreview(
        schedule.upload_start_time,
        schedule.upload_interval_minutes,
        schedule.daily_upload_cap,
      ),
    [schedule.upload_start_time, schedule.upload_interval_minutes, schedule.daily_upload_cap],
  );

  const halfFresh = Math.ceil(schedule.daily_upload_cap / 2);
  const halfBacklog = Math.floor(schedule.daily_upload_cap / 2);

  return (
    <div className="space-y-5">
      <PanelHeader
        title="Schedule"
        description="Automated 5 PM NY edit + 7 AM NY upload cadence pulling a 50/50 split from fresh Cclips/ and oldest Pclips/ backlog."
        rightSlot={
          <span className="rounded-full border border-border bg-accent px-3 py-1 font-mono text-[11px] tabular-nums text-[var(--cf-text-secondary)]">
            <RollingNumber value={schedule.daily_upload_cap} />/day · every{' '}
            <RollingNumber value={schedule.upload_interval_minutes} />m
          </span>
        }
      />

      {/* Card 1: Daily Edit & Upload Schedule */}
      <StudioCard title="Daily Edit & Upload Schedule">
        <div className="space-y-5">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div>
              <FieldLabel htmlFor="schedule-edit-start" hint="24h HH:MM">
                Edit Window Start
              </FieldLabel>
              <div className="relative">
                <Clock className="pointer-events-none absolute top-2.5 left-3.5 h-3.5 w-3.5 text-muted-foreground" />
                <input
                  id="schedule-edit-start"
                  type="time"
                  value={schedule.edit_start_time}
                  onChange={(e) => updateSchedule({ edit_start_time: e.target.value })}
                  className="w-full rounded-full border border-border bg-accent py-2 pr-3.5 pl-9 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                />
              </div>
            </div>

            <div>
              <FieldLabel htmlFor="schedule-upload-start" hint="24h HH:MM">
                Upload Window Start
              </FieldLabel>
              <div className="relative">
                <CalendarClock className="pointer-events-none absolute top-2.5 left-3.5 h-3.5 w-3.5 text-muted-foreground" />
                <input
                  id="schedule-upload-start"
                  type="time"
                  value={schedule.upload_start_time}
                  onChange={(e) => updateSchedule({ upload_start_time: e.target.value })}
                  className="w-full rounded-full border border-border bg-accent py-2 pr-3.5 pl-9 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                />
              </div>
            </div>

            <div>
              <FieldLabel htmlFor="schedule-timezone" hint="IANA Zone">
                Scheduler Timezone
              </FieldLabel>
              <StudioSelect
                id="schedule-timezone"
                aria-label="Scheduler Timezone"
                value={schedule.timezone}
                onChange={(timezone) => updateSchedule({ timezone })}
                options={[
                  ...COMMON_TIMEZONES.map((tz) => ({ value: tz, label: tz })),
                  ...(!COMMON_TIMEZONES.includes(schedule.timezone)
                    ? [{ value: schedule.timezone, label: schedule.timezone }]
                    : []),
                ]}
              />
            </div>
          </div>

          <div className="cf-recessed-surface grid grid-cols-1 gap-5 rounded-2xl p-4 md:grid-cols-3">
            <SliderField
              id="schedule-interval"
              label="Upload Cadence (Gap)"
              value={schedule.upload_interval_minutes}
              min={5}
              max={120}
              step={5}
              unit=" min"
              onChange={(upload_interval_minutes) => updateSchedule({ upload_interval_minutes })}
            />
            <SliderField
              id="schedule-daily-cap"
              label="Daily Upload Cap"
              value={schedule.daily_upload_cap}
              min={1}
              max={16}
              step={1}
              unit=" clips"
              hint={`50/50 split: ${halfFresh} fresh + ${halfBacklog} Pclips/`}
              onChange={(daily_upload_cap) => updateSchedule({ daily_upload_cap })}
            />
            <SliderField
              id="schedule-backlog-days"
              label="7-Day Backlog Alert"
              value={schedule.backlog_alert_days}
              min={1}
              max={30}
              step={1}
              unit=" days"
              hint="Gmail SMTP alert after N days."
              onChange={(backlog_alert_days) => updateSchedule({ backlog_alert_days })}
            />
          </div>

          {/* Target Upload Platforms */}
          <div className="space-y-2.5">
            <FieldLabel hint="Dispatched sequentially per slot">Target Upload Platforms</FieldLabel>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              {PLATFORM_OPTIONS.map((plat) => {
                const active = schedule.platforms.includes(plat.id);
                return (
                  <CircularSelectButton
                    key={plat.id}
                    selected={active}
                    fillClassName="bg-accent"
                    data-testid={`platform-toggle-${plat.id}`}
                    onClick={() => togglePlatform(plat.id)}
                    contentClassName="flex w-full items-center justify-between"
                    className={`cursor-pointer rounded-2xl border p-4 text-left transition-[border-color,box-shadow,opacity] duration-200 ${
                      active
                        ? 'border-[var(--cf-outline-strong)] shadow-sm'
                        : 'border-border bg-accent/35 opacity-60 hover:opacity-85'
                    }`}
                  >
                    <div className="min-w-0 pr-2">
                      <div className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
                        <Share2 className="h-3.5 w-3.5 shrink-0" />
                        <span>{plat.label}</span>
                      </div>
                      <div className="mt-1 truncate text-[11px] text-muted-foreground">
                        {plat.destination}
                      </div>
                    </div>
                    <span
                      className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full border transition-colors ${
                        active
                          ? 'border-transparent bg-primary text-primary-foreground'
                          : 'border-border bg-background'
                      }`}
                    >
                      {active && <Check className="h-3 w-3" />}
                    </span>
                  </CircularSelectButton>
                );
              })}
            </div>
          </div>

          {/* Monochrome Computed Daily Timeline */}
          <div className="cf-recessed-surface rounded-2xl p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs font-semibold text-foreground">
                <Bell className="h-3.5 w-3.5" />
                Computed Daily Timeline ({schedule.timezone})
              </div>
              <span className="font-mono text-[11px] text-muted-foreground">
                Edit @ {schedule.edit_start_time} → {dailySlots.length} upload slots
              </span>
            </div>
            <div className="flex flex-wrap gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--cf-outline-strong)] bg-primary px-3 py-1 font-mono text-[11px] font-medium text-primary-foreground">
                {schedule.edit_start_time} · Edit Window
              </span>
              {dailySlots.map((slot, idx) => (
                <span
                  key={`${slot}-${idx}`}
                  data-testid={`schedule-slot-${idx}`}
                  className="inline-flex items-center gap-1.5 rounded-full border border-border bg-accent px-3 py-1 font-mono text-[11px] text-foreground"
                >
                  <span className="h-1.5 w-1.5 rounded-full bg-foreground" />
                  {slot} · #{idx + 1}
                </span>
              ))}
            </div>
          </div>

          <div>
            <FieldLabel htmlFor="schedule-state-file">Scheduler State JSON Path</FieldLabel>
            <input
              id="schedule-state-file"
              type="text"
              value={schedule.state_file}
              onChange={(e) => updateSchedule({ state_file: e.target.value })}
              className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
            />
          </div>
        </div>
      </StudioCard>

      {/* Card 2: Platform Uploader Defaults */}
      <StudioCard
        title="Platform Uploader Defaults"
        description="Non-secret metadata settings for YouTube Shorts & Meta Graph API (tokens stay strictly in .env / GitHub Secrets)."
      >
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div className="space-y-1.5">
            <FieldLabel>YouTube Privacy Status</FieldLabel>
            <SegmentedControl<YouTubePrivacyStatus>
              aria-label="YouTube Privacy Status"
              fullWidth
              size="sm"
              value={uploader.youtube_privacy_status}
              onChange={(youtube_privacy_status) => updateUploader({ youtube_privacy_status })}
              options={[
                { value: 'public', label: 'Public' },
                { value: 'unlisted', label: 'Unlisted' },
                { value: 'private', label: 'Private' },
              ]}
            />
          </div>

          <div>
            <FieldLabel htmlFor="uploader-yt-cat">YouTube Category ID</FieldLabel>
            <StudioSelect
              id="uploader-yt-cat"
              aria-label="YouTube Category ID"
              value={uploader.youtube_category_id}
              onChange={(youtube_category_id) => updateUploader({ youtube_category_id })}
              options={[
                { value: '20', label: '20 — Gaming (Default)' },
                { value: '24', label: '24 — Entertainment' },
                { value: '23', label: '23 — Comedy' },
                { value: '22', label: '22 — People & Blogs' },
                { value: '17', label: '17 — Sports' },
              ]}
            />
          </div>

          <div>
            <FieldLabel htmlFor="uploader-graph-ver">Meta Graph API Version</FieldLabel>
            <input
              id="uploader-graph-ver"
              type="text"
              value={uploader.graph_api_version}
              onChange={(e) => updateUploader({ graph_api_version: e.target.value })}
              className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
            />
          </div>

          <SliderField
            id="uploader-timeout"
            label="Upload HTTP Timeout"
            value={uploader.request_timeout_seconds}
            min={30}
            max={300}
            step={10}
            unit="s"
            onChange={(request_timeout_seconds) => updateUploader({ request_timeout_seconds })}
          />
        </div>
      </StudioCard>

      {/* Card 3: Custom Platform Connectors (API) */}
      <StudioCard
        title="Custom Platform Connectors (API)"
        description="Plug-and-play REST API destinations for automated uploads and analytics alongside YouTube, Instagram & Facebook."
        badge={`${customPlatforms.filter((c) => c.enabled).length}/${customPlatforms.length} active`}
        rightSlot={
          <TactileButton
            type="button"
            data-testid="add-custom-platform-btn"
            spotlight
            onClick={addCustomPlatform}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-primary px-4 py-1.5 text-xs font-semibold text-primary-foreground shadow-[0_0_16px_rgba(255,255,255,0.16)] transition-opacity hover:opacity-90"
          >
            <Plus className="h-3.5 w-3.5" />
            Add Custom Platform (API)
          </TactileButton>
        }
      >
        <div className="space-y-4">
          <div className="cf-recessed-surface flex items-start gap-2.5 rounded-2xl px-4 py-3 text-xs text-[var(--cf-text-secondary)]">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-foreground" />
            <span>
              <strong className="text-foreground">Secret Hygiene:</strong> Enter only the{' '}
              <code className="font-mono text-foreground">.env</code> / GitHub Secret environment
              variable <strong className="text-foreground">NAME</strong> (e.g.{' '}
              <code className="font-mono text-foreground">TIKTOK_ACCESS_TOKEN</code>), never raw
              token values.
            </span>
          </div>

          {customPlatforms.length === 0 ? (
            <div className="cf-recessed-surface rounded-2xl border border-dashed border-border p-6 text-center text-xs text-muted-foreground">
              No custom API platforms configured yet. Click{' '}
              <strong className="text-foreground">+ Add Custom Platform (API)</strong> to connect
              TikTok, X, Rumble, LinkedIn, or any REST webhook.
            </div>
          ) : (
            <div className="space-y-3">
              {customPlatforms.map((cp, idx) => {
                const isExpanded = expandedCustomIdx === idx;
                const badUploadEnv = looksLikeRawSecret(cp.upload.api_key_env_var);
                const badAnalyticsEnv = looksLikeRawSecret(cp.analytics.api_key_env_var);

                return (
                  <div
                    key={`${cp.id}-${idx}`}
                    data-testid={`custom-platform-card-${idx}`}
                    className={`rounded-2xl border p-4 transition-all ${
                      cp.enabled
                        ? 'border-border bg-accent/65'
                        : 'border-border/50 bg-accent/25 opacity-60'
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div className="flex items-center gap-3">
                        <span className="flex h-8 w-8 items-center justify-center rounded-full border border-border bg-background text-foreground">
                          <Plug className="h-3.5 w-3.5" />
                        </span>
                        <div>
                          <div className="flex items-center gap-2 text-xs font-semibold text-foreground">
                            <span>{cp.name || cp.id}</span>
                            <span className="rounded-full border border-border bg-background px-2 py-0.5 font-mono text-[10px] text-muted-foreground">
                              {cp.id}
                            </span>
                          </div>
                          <div className="mt-0.5 text-[11px] text-muted-foreground">
                            Upload: {cp.upload.enabled ? cp.upload.payload_mode : 'off'} · Analytics:{' '}
                            {cp.analytics.enabled ? 'enabled' : 'off'}
                          </div>
                        </div>
                      </div>

                      <div className="flex items-center gap-2">
                        <ToggleSwitch
                          id={`custom-plat-enabled-${idx}`}
                          checked={cp.enabled}
                          onChange={(enabled) => updateCustomPlatform(idx, { enabled })}
                          label=""
                        />
                        <TactileButton
                          type="button"
                          onClick={() => setExpandedCustomIdx(isExpanded ? null : idx)}
                          className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-border bg-background px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
                        >
                          {isExpanded ? (
                            <>
                              <ChevronUp className="h-3.5 w-3.5" /> Hide
                            </>
                          ) : (
                            <>
                              <ChevronDown className="h-3.5 w-3.5" /> Configure
                            </>
                          )}
                        </TactileButton>
                        <motion.button
                          type="button"
                          whileTap={!prefersReduced ? { scale: 0.88 } : undefined}
                          transition={TACTILE_PRESS_SPRING}
                          aria-label={`Remove ${cp.name}`}
                          onClick={() => removeCustomPlatform(idx)}
                          className="cursor-pointer rounded-full p-1.5 text-muted-foreground transition-colors hover:bg-background hover:text-foreground"
                        >
                          <Trash2 className="h-4 w-4" />
                        </motion.button>
                      </div>
                    </div>

                    <AnimatePresence initial={false}>
                    {isExpanded && (
                      <motion.div
                        key={`cp-expand-${idx}`}
                        initial={prefersReduced ? { opacity: 0 } : { opacity: 0, height: 0 }}
                        animate={{ opacity: 1, height: 'auto' }}
                        exit={prefersReduced ? { opacity: 0 } : { opacity: 0, height: 0 }}
                        transition={SOFT_LAYOUT_SPRING}
                        className="overflow-hidden"
                      >
                      <div className="mt-4 space-y-4 border-t border-border pt-4">
                        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                          <div>
                            <FieldLabel htmlFor={`cp-name-${idx}`}>Display Name</FieldLabel>
                            <input
                              id={`cp-name-${idx}`}
                              type="text"
                              value={cp.name}
                              onChange={(e) => updateCustomPlatform(idx, { name: e.target.value })}
                              className="w-full rounded-full border border-border bg-background/70 px-3.5 py-1.5 text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                            />
                          </div>
                          <div>
                            <FieldLabel htmlFor={`cp-id-${idx}`}>Slug ID</FieldLabel>
                            <input
                              id={`cp-id-${idx}`}
                              type="text"
                              value={cp.id}
                              onChange={(e) => updateCustomPlatform(idx, { id: e.target.value })}
                              className="w-full rounded-full border border-border bg-background/70 px-3.5 py-1.5 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                            />
                          </div>
                          <div>
                            <FieldLabel htmlFor={`cp-color-${idx}`}>Accent Color</FieldLabel>
                            <input
                              id={`cp-color-${idx}`}
                              type="text"
                              value={cp.accent_color ?? '#FAFAFA'}
                              onChange={(e) =>
                                updateCustomPlatform(idx, { accent_color: e.target.value })
                              }
                              className="w-full rounded-full border border-border bg-background/70 px-3.5 py-1.5 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                            />
                          </div>
                        </div>

                        {/* Upload API Config */}
                        <div className="cf-recessed-surface space-y-3 rounded-2xl p-4">
                          <ToggleSwitch
                            id={`cp-up-enabled-${idx}`}
                            checked={cp.upload.enabled}
                            onChange={(enabled) =>
                              updateCustomPlatform(idx, { upload: { ...cp.upload, enabled } })
                            }
                            label="Upload Connector"
                            description="Dispatch edited 9:16 clips to this HTTP endpoint."
                          />
                          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                            <div className="sm:col-span-2">
                              <FieldLabel htmlFor={`cp-up-url-${idx}`}>
                                Upload Endpoint URL
                              </FieldLabel>
                              <input
                                id={`cp-up-url-${idx}`}
                                type="text"
                                value={cp.upload.endpoint_url}
                                placeholder="https://api.example.com/v1/videos"
                                onChange={(e) =>
                                  updateCustomPlatform(idx, {
                                    upload: { ...cp.upload, endpoint_url: e.target.value },
                                  })
                                }
                                className="w-full rounded-full border border-border bg-background/70 px-3.5 py-1.5 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                              />
                            </div>
                            <div>
                              <FieldLabel htmlFor={`cp-up-method-${idx}`}>HTTP Method</FieldLabel>
                              <StudioSelect<'POST' | 'PUT'>
                                id={`cp-up-method-${idx}`}
                                aria-label="Upload HTTP Method"
                                size="sm"
                                value={cp.upload.method}
                                onChange={(method) =>
                                  updateCustomPlatform(idx, {
                                    upload: { ...cp.upload, method },
                                  })
                                }
                                className="bg-background/70"
                                options={[
                                  { value: 'POST', label: 'POST' },
                                  { value: 'PUT', label: 'PUT' },
                                ]}
                              />
                            </div>
                            <div>
                              <FieldLabel htmlFor={`cp-up-auth-${idx}`}>Auth Type</FieldLabel>
                              <StudioSelect<'bearer' | 'header' | 'none'>
                                id={`cp-up-auth-${idx}`}
                                aria-label="Upload Auth Type"
                                size="sm"
                                value={cp.upload.auth_type}
                                onChange={(auth_type) =>
                                  updateCustomPlatform(idx, {
                                    upload: { ...cp.upload, auth_type },
                                  })
                                }
                                className="bg-background/70"
                                options={[
                                  { value: 'bearer', label: 'Bearer Token' },
                                  { value: 'header', label: 'Header Key' },
                                  { value: 'none', label: 'None' },
                                ]}
                              />
                            </div>
                            <div>
                              <FieldLabel htmlFor={`cp-up-hdr-${idx}`}>Auth Header Name</FieldLabel>
                              <input
                                id={`cp-up-hdr-${idx}`}
                                type="text"
                                value={cp.upload.auth_header_name}
                                onChange={(e) =>
                                  updateCustomPlatform(idx, {
                                    upload: { ...cp.upload, auth_header_name: e.target.value },
                                  })
                                }
                                className="w-full rounded-full border border-border bg-background/70 px-3.5 py-1.5 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                              />
                            </div>
                            <div>
                              <FieldLabel htmlFor={`cp-up-env-${idx}`} hint="Env var NAME only">
                                API Key Env Var
                              </FieldLabel>
                              <input
                                id={`cp-up-env-${idx}`}
                                type="text"
                                value={cp.upload.api_key_env_var}
                                placeholder="MY_PLATFORM_TOKEN"
                                onChange={(e) =>
                                  updateCustomPlatform(idx, {
                                    upload: { ...cp.upload, api_key_env_var: e.target.value },
                                  })
                                }
                                className={`w-full rounded-full border bg-background/70 px-3.5 py-1.5 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)] ${
                                  badUploadEnv ? 'border-foreground' : 'border-border'
                                }`}
                              />
                              {badUploadEnv && (
                                <p className="mt-1 flex items-center gap-1 text-[11px] font-medium text-foreground">
                                  <AlertTriangle className="h-3 w-3" />
                                  Use env var NAME only, not a raw secret.
                                </p>
                              )}
                            </div>
                            <div>
                              <FieldLabel htmlFor={`cp-up-mode-${idx}`}>Payload Mode</FieldLabel>
                              <StudioSelect<'multipart_file' | 'json_video_url'>
                                id={`cp-up-mode-${idx}`}
                                aria-label="Upload Payload Mode"
                                size="sm"
                                value={cp.upload.payload_mode}
                                onChange={(payload_mode) =>
                                  updateCustomPlatform(idx, {
                                    upload: { ...cp.upload, payload_mode },
                                  })
                                }
                                className="bg-background/70"
                                options={[
                                  { value: 'multipart_file', label: 'multipart_file (MP4 upload)' },
                                  { value: 'json_video_url', label: 'json_video_url (JSON payload)' },
                                ]}
                              />
                            </div>
                            <div>
                              <FieldLabel htmlFor={`cp-up-field-${idx}`}>File Field Name</FieldLabel>
                              <input
                                id={`cp-up-field-${idx}`}
                                type="text"
                                value={cp.upload.file_field_name}
                                onChange={(e) =>
                                  updateCustomPlatform(idx, {
                                    upload: { ...cp.upload, file_field_name: e.target.value },
                                  })
                                }
                                className="w-full rounded-full border border-border bg-background/70 px-3.5 py-1.5 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                              />
                            </div>
                          </div>
                        </div>

                        {/* Analytics API Config */}
                        <div className="cf-recessed-surface space-y-3 rounded-2xl p-4">
                          <ToggleSwitch
                            id={`cp-an-enabled-${idx}`}
                            checked={cp.analytics.enabled}
                            onChange={(enabled) =>
                              updateCustomPlatform(idx, {
                                analytics: { ...cp.analytics, enabled },
                              })
                            }
                            label="Analytics Connector"
                            description="Fetch live metrics via dot-notation JSON paths."
                          />
                          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                            <div className="sm:col-span-2">
                              <FieldLabel htmlFor={`cp-an-url-${idx}`}>
                                Analytics Endpoint URL
                              </FieldLabel>
                              <input
                                id={`cp-an-url-${idx}`}
                                type="text"
                                value={cp.analytics.endpoint_url}
                                placeholder="https://api.example.com/v1/analytics"
                                onChange={(e) =>
                                  updateCustomPlatform(idx, {
                                    analytics: { ...cp.analytics, endpoint_url: e.target.value },
                                  })
                                }
                                className="w-full rounded-full border border-border bg-background/70 px-3.5 py-1.5 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                              />
                            </div>
                            <div>
                              <FieldLabel htmlFor={`cp-an-env-${idx}`} hint="Env var NAME only">
                                Analytics Key Env Var
                              </FieldLabel>
                              <input
                                id={`cp-an-env-${idx}`}
                                type="text"
                                value={cp.analytics.api_key_env_var}
                                placeholder="MY_PLATFORM_TOKEN"
                                onChange={(e) =>
                                  updateCustomPlatform(idx, {
                                    analytics: {
                                      ...cp.analytics,
                                      api_key_env_var: e.target.value,
                                    },
                                  })
                                }
                                className={`w-full rounded-full border bg-background/70 px-3.5 py-1.5 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)] ${
                                  badAnalyticsEnv ? 'border-foreground' : 'border-border'
                                }`}
                              />
                              {badAnalyticsEnv && (
                                <p className="mt-1 flex items-center gap-1 text-[11px] font-medium text-foreground">
                                  <AlertTriangle className="h-3 w-3" />
                                  Use env var NAME only, not a raw secret.
                                </p>
                              )}
                            </div>
                            {(
                              [
                                ['views_path', 'Views Path'],
                                ['likes_path', 'Likes Path'],
                                ['comments_path', 'Comments Path'],
                                ['shares_path', 'Shares Path'],
                                ['followers_path', 'Followers Path'],
                              ] as const
                            ).map(([fieldKey, label]) => (
                              <div key={fieldKey}>
                                <FieldLabel htmlFor={`cp-an-${fieldKey}-${idx}`}>{label}</FieldLabel>
                                <input
                                  id={`cp-an-${fieldKey}-${idx}`}
                                  type="text"
                                  value={cp.analytics.metrics_map[fieldKey]}
                                  onChange={(e) =>
                                    updateCustomPlatform(idx, {
                                      analytics: {
                                        ...cp.analytics,
                                        metrics_map: {
                                          ...cp.analytics.metrics_map,
                                          [fieldKey]: e.target.value,
                                        },
                                      },
                                    })
                                  }
                                  className="w-full rounded-full border border-border bg-background/70 px-3.5 py-1.5 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                                />
                              </div>
                            ))}
                          </div>
                        </div>
                      </div>
                      </motion.div>
                    )}
                    </AnimatePresence>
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
