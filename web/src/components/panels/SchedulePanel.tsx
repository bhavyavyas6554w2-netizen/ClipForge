import { useMemo } from 'react';
import { Bell, CalendarClock, Check, Clock, Share2 } from 'lucide-react';
import { COMMON_TIMEZONES, PLATFORM_OPTIONS } from '../../data/presets';
import type { ClipForgeConfig, SocialPlatform, YouTubePrivacyStatus } from '../../types/config';
import { computeDailyUploadSlotsPreview } from '../../utils/configSchema';
import { SegmentedControl } from '../ui/SegmentedControl';
import { FieldLabel, SliderField, StudioCard } from '../ui/StudioControls';

interface SchedulePanelProps {
  config: ClipForgeConfig;
  onChange: (updater: (prev: ClipForgeConfig) => ClipForgeConfig) => void;
}

export function SchedulePanel({ config, onChange }: SchedulePanelProps) {
  const { schedule, uploader } = config;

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
      <StudioCard
        title="Daily Edit & Upload Schedule"
        description="50/50 split pulls half from today's fresh Cclips/ and half from oldest Pclips/ backlog when available."
        badge={`${schedule.daily_upload_cap}/day • every ${schedule.upload_interval_minutes}m`}
      >
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <FieldLabel htmlFor="schedule-edit-start" hint="24h HH:MM">
                Edit Window Start
              </FieldLabel>
              <div className="relative">
                <Clock className="pointer-events-none absolute top-2.5 left-3 h-3.5 w-3.5 text-muted-foreground" />
                <input
                  id="schedule-edit-start"
                  type="time"
                  value={schedule.edit_start_time}
                  onChange={(e) => updateSchedule({ edit_start_time: e.target.value })}
                  className="w-full rounded-lg border border-border bg-muted py-2 pr-3 pl-9 font-mono text-xs text-foreground outline-none focus:border-primary"
                />
              </div>
            </div>

            <div>
              <FieldLabel htmlFor="schedule-upload-start" hint="24h HH:MM">
                Upload Window Start
              </FieldLabel>
              <div className="relative">
                <CalendarClock className="pointer-events-none absolute top-2.5 left-3 h-3.5 w-3.5 text-muted-foreground" />
                <input
                  id="schedule-upload-start"
                  type="time"
                  value={schedule.upload_start_time}
                  onChange={(e) => updateSchedule({ upload_start_time: e.target.value })}
                  className="w-full rounded-lg border border-border bg-muted py-2 pr-3 pl-9 font-mono text-xs text-foreground outline-none focus:border-primary"
                />
              </div>
            </div>

            <div>
              <FieldLabel htmlFor="schedule-timezone" hint="IANA Zone">
                Scheduler Timezone
              </FieldLabel>
              <select
                id="schedule-timezone"
                value={COMMON_TIMEZONES.includes(schedule.timezone) ? schedule.timezone : '__custom'}
                onChange={(e) => {
                  if (e.target.value !== '__custom') {
                    updateSchedule({ timezone: e.target.value });
                  }
                }}
                className="w-full rounded-lg border border-border bg-muted px-3 py-2 text-xs text-foreground outline-none focus:border-primary"
              >
                {COMMON_TIMEZONES.map((tz) => (
                  <option key={tz} value={tz}>
                    {tz}
                  </option>
                ))}
                {!COMMON_TIMEZONES.includes(schedule.timezone) && (
                  <option value="__custom">{schedule.timezone}</option>
                )}
              </select>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-5 rounded-xl border border-border/70 bg-muted/25 p-4 md:grid-cols-3">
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
              label="7-Day Backlog Alert Threshold"
              value={schedule.backlog_alert_days}
              min={1}
              max={30}
              step={1}
              unit=" days"
              hint="Telegram Bot alert after N days in Pclips/."
              onChange={(backlog_alert_days) => updateSchedule({ backlog_alert_days })}
            />
          </div>

          {/* Target Platforms */}
          <div className="space-y-2.5">
            <FieldLabel hint="Checked sequentially per slot">Target Upload Platforms</FieldLabel>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              {PLATFORM_OPTIONS.map((plat) => {
                const active = schedule.platforms.includes(plat.id);
                return (
                  <button
                    key={plat.id}
                    type="button"
                    data-testid={`platform-toggle-${plat.id}`}
                    onClick={() => togglePlatform(plat.id)}
                    className={`flex cursor-pointer items-center justify-between rounded-xl border p-3.5 text-left transition-all ${
                      active
                        ? 'border-primary bg-primary/12 ring-1 ring-primary/35'
                        : 'border-border bg-muted/35 opacity-70 hover:border-slate-500'
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
                        <Share2 className="h-3.5 w-3.5 text-primary" />
                        {plat.label}
                      </div>
                      <div className="mt-1 text-[11px] text-muted-foreground">
                        {plat.destination}
                      </div>
                    </div>
                    <span
                      className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-md border ${
                        active
                          ? 'border-primary bg-primary text-primary-foreground'
                          : 'border-border bg-background'
                      }`}
                    >
                      {active && <Check className="h-3.5 w-3.5" />}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Live Daily Cadence Timeline Preview */}
          <div className="rounded-xl border border-border/70 bg-background/60 p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs font-semibold text-foreground">
                <Bell className="h-3.5 w-3.5 text-primary" />
                Computed Daily Timeline ({schedule.timezone})
              </div>
              <span className="font-mono text-[11px] text-muted-foreground">
                Edit @ {schedule.edit_start_time} → {dailySlots.length} upload slots
              </span>
            </div>
            <div className="flex flex-wrap gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-lg border border-sky-500/30 bg-sky-500/10 px-2.5 py-1.5 font-mono text-[11px] text-sky-300">
                {schedule.edit_start_time} • Edit Window
              </span>
              {dailySlots.map((slot, idx) => (
                <span
                  key={`${slot}-${idx}`}
                  data-testid={`schedule-slot-${idx}`}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-muted px-2.5 py-1.5 font-mono text-[11px] text-slate-200"
                >
                  <span className="h-1.5 w-1.5 rounded-full bg-primary" />
                  {slot} • Slot #{idx + 1}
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
              className="w-full rounded-lg border border-border bg-muted px-3 py-2 font-mono text-xs text-foreground outline-none focus:border-primary"
            />
          </div>
        </div>
      </StudioCard>

      {/* Uploader API Settings */}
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
            <select
              id="uploader-yt-cat"
              value={uploader.youtube_category_id}
              onChange={(e) => updateUploader({ youtube_category_id: e.target.value })}
              className="w-full rounded-lg border border-border bg-muted px-3 py-2 text-xs text-foreground outline-none focus:border-primary"
            >
              <option value="20">20 — Gaming (Default)</option>
              <option value="24">24 — Entertainment</option>
              <option value="23">23 — Comedy</option>
              <option value="22">22 — People &amp; Blogs</option>
              <option value="17">17 — Sports</option>
            </select>
          </div>

          <div>
            <FieldLabel htmlFor="uploader-graph-ver">Meta Graph API Version</FieldLabel>
            <input
              id="uploader-graph-ver"
              type="text"
              value={uploader.graph_api_version}
              onChange={(e) => updateUploader({ graph_api_version: e.target.value })}
              className="w-full rounded-lg border border-border bg-muted px-3 py-2 font-mono text-xs text-foreground outline-none focus:border-primary"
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
    </div>
  );
}
