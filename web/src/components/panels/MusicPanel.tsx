import { useEffect, useMemo, useRef, useState, type ChangeEvent } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import {
  AudioLines,
  ExternalLink,
  FolderOpen,
  Music,
  Pause,
  Play,
  Plus,
  Repeat,
  RotateCcw,
  Shuffle,
  Trash2,
  Zap,
} from 'lucide-react';
import {
  AUTO_DUCK_PRESETS,
  DEFAULT_MUSIC_TRACKS,
  MUSIC_ENERGIES,
  MUSIC_MOODS,
  MUSIC_POOL_STRATEGIES,
  MUSIC_SOURCES,
} from '../../data/presets';
import type {
  ClipForgeConfig,
  MusicEnergy,
  MusicMood,
  MusicPoolStrategy,
  MusicSelectionMode,
  MusicSource,
  MusicTrackConfig,
  MusicVolumeMode,
} from '../../types/config';
import { PANEL_TRANSITION, SOFT_LAYOUT_SPRING, TACTILE_PRESS_SPRING } from '../../utils/motion';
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

interface MusicPanelProps {
  config: ClipForgeConfig;
  onChange: (updater: (prev: ClipForgeConfig) => ClipForgeConfig) => void;
}

const YOUTUBE_AUDIO_LIBRARY_URL = 'https://studio.youtube.com/channel/UC/music';
const MAX_ACTIVE_POOL_TRACKS = 6;

const STRATEGY_ICONS: Record<MusicPoolStrategy, typeof Zap> = {
  energy_match: Zap,
  round_robin: Repeat,
  random_no_repeat: Shuffle,
};

function dbToLinearGain(db: number): number {
  return Math.min(1, Math.max(0.02, Math.pow(10, db / 20)));
}

function toSafeBlobAudioSrc(url: string | null): string | undefined {
  if (!url) return undefined;
  try {
    const parsed = new URL(url);
    return parsed.protocol === 'blob:' ? parsed.href : undefined;
  } catch {
    return undefined;
  }
}

export function MusicPanel({ config, onChange }: MusicPanelProps) {
  const { music } = config.editor;
  const activeTracks = useMemo(() => music.tracks.filter((t) => t.enabled), [music.tracks]);
  const activeCount = activeTracks.length;

  const audioInputRef = useRef<HTMLInputElement>(null);
  const audioElRef = useRef<HTMLAudioElement | null>(null);
  const [auditionUrl, setAuditionUrl] = useState<string | null>(null);
  const [auditionName, setAuditionName] = useState<string>('');
  const [isAuditionPlaying, setIsAuditionPlaying] = useState(false);
  const [simulateSpeechDuck, setSimulateSpeechDuck] = useState(false);
  const prefersReduced = useReducedMotion();

  const updateMusic = (patch: Partial<typeof music>) => {
    onChange((prev) => ({
      ...prev,
      editor: {
        ...prev.editor,
        music: { ...prev.editor.music, ...patch },
      },
    }));
  };

  const updateTrack = (index: number, patch: Partial<MusicTrackConfig>) => {
    onChange((prev) => {
      const tracks = prev.editor.music.tracks;
      const target = tracks[index];
      if (!target) return prev;
      if (patch.enabled === true && !target.enabled) {
        const currentActive = tracks.filter((t) => t.enabled).length;
        if (currentActive >= MAX_ACTIVE_POOL_TRACKS) {
          return prev;
        }
      }
      const nextTracks = tracks.map((t, i) => (i === index ? { ...t, ...patch } : t));
      const curFixed = prev.editor.music.fixed_track_id;
      const fixedStillEnabled = nextTracks.some((t) => t.id === curFixed && t.enabled);
      const nextFixed = fixedStillEnabled
        ? curFixed
        : (nextTracks.find((t) => t.enabled)?.id ?? '');
      return {
        ...prev,
        editor: {
          ...prev.editor,
          music: { ...prev.editor.music, tracks: nextTracks, fixed_track_id: nextFixed },
        },
      };
    });
  };

  const addTrack = () => {
    if (activeCount >= MAX_ACTIVE_POOL_TRACKS) return;
    onChange((prev) => {
      const existing = prev.editor.music.tracks;
      let nextNum = existing.length + 1;
      const usedIds = new Set(existing.map((t) => t.id));
      while (usedIds.has(`track_${String(nextNum).padStart(2, '0')}`)) {
        nextNum += 1;
      }
      const id = `track_${String(nextNum).padStart(2, '0')}`;
      const created: MusicTrackConfig = {
        id,
        title: `Custom Track ${nextNum}`,
        filename: `custom_track_${nextNum}.mp3`,
        mood: 'hype',
        energy: 'high',
        enabled: true,
        source_note: 'YouTube Studio Audio Library',
      };
      return {
        ...prev,
        editor: {
          ...prev.editor,
          music: {
            ...prev.editor.music,
            tracks: [...existing, created],
          },
        },
      };
    });
  };

  const removeTrack = (index: number) => {
    onChange((prev) => {
      const removed = prev.editor.music.tracks[index];
      const nextTracks = prev.editor.music.tracks.filter((_, i) => i !== index);
      const nextFixed =
        removed && prev.editor.music.fixed_track_id === removed.id
          ? (nextTracks.find((t) => t.enabled)?.id ?? '')
          : prev.editor.music.fixed_track_id;
      return {
        ...prev,
        editor: {
          ...prev.editor,
          music: {
            ...prev.editor.music,
            tracks: nextTracks,
            fixed_track_id: nextFixed,
          },
        },
      };
    });
  };

  const restoreDefaultTracks = () => {
    const restored = DEFAULT_MUSIC_TRACKS.map((t) => ({ ...t }));
    const curFixed = music.fixed_track_id;
    const fixedEnabled = restored.some((t) => t.id === curFixed && t.enabled);
    updateMusic({
      tracks: restored,
      fixed_track_id: fixedEnabled ? curFixed : (restored.find((t) => t.enabled)?.id ?? 'track_01'),
    });
  };

  const effectivePreviewGain = useMemo(() => {
    if (music.volume_mode === 'manual') {
      return Math.min(1, Math.max(0, music.manual_volume));
    }
    const targetDb = simulateSpeechDuck ? music.auto_duck_level_db : music.auto_normal_level_db;
    return dbToLinearGain(targetDb);
  }, [
    music.volume_mode,
    music.manual_volume,
    music.auto_duck_level_db,
    music.auto_normal_level_db,
    simulateSpeechDuck,
  ]);

  useEffect(() => {
    if (audioElRef.current) {
      audioElRef.current.volume = effectivePreviewGain;
    }
  }, [effectivePreviewGain]);

  useEffect(() => {
    if (!music.enabled && audioElRef.current) {
      audioElRef.current.pause();
      setIsAuditionPlaying(false);
    }
  }, [music.enabled]);

  useEffect(() => {
    return () => {
      if (auditionUrl) {
        URL.revokeObjectURL(auditionUrl);
      }
    };
  }, [auditionUrl]);

  const handleAuditionFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    if (file.type && !file.type.startsWith('audio/')) {
      return;
    }
    if (auditionUrl) {
      URL.revokeObjectURL(auditionUrl);
    }
    const nextUrl = URL.createObjectURL(file);
    setAuditionUrl(nextUrl);
    setAuditionName(file.name);
    setIsAuditionPlaying(false);
  };

  const toggleAuditionPlayback = async () => {
    const el = audioElRef.current;
    if (!el || !auditionUrl) return;
    if (isAuditionPlaying) {
      el.pause();
      setIsAuditionPlaying(false);
    } else {
      el.volume = effectivePreviewGain;
      try {
        await el.play();
        setIsAuditionPlaying(true);
      } catch {
        setIsAuditionPlaying(false);
      }
    }
  };

  const activeDuckPreset = useMemo(() => {
    return (
      AUTO_DUCK_PRESETS.find(
        (p) =>
          Math.abs(p.duckDb - music.auto_duck_level_db) < 0.6 &&
          Math.abs(p.normalDb - music.auto_normal_level_db) < 0.6,
      )?.id ?? null
    );
  }, [music.auto_duck_level_db, music.auto_normal_level_db]);

  const fixedSelectedTrack =
    activeTracks.find((t) => t.id === music.fixed_track_id) ?? activeTracks[0] ?? null;

  return (
    <div className="space-y-5">
      <PanelHeader
        title="Music"
        description="Royalty-free background soundtrack mixed into 9:16 renders with speech-aware ducking."
        rightSlot={
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="rounded-full border border-border bg-accent px-3 py-1 font-mono text-[11px] tabular-nums text-[var(--cf-text-secondary)]">
              {music.enabled
                ? music.volume_mode === 'auto'
                  ? 'Auto Duck'
                  : `Manual ${Math.round(music.manual_volume * 100)}%`
                : 'Disabled'}
            </span>
            <ToggleSwitch
              id="music-enabled"
              checked={music.enabled}
              onChange={(enabled) => updateMusic({ enabled })}
              label="Enable Background Music"
            />
          </div>
        }
      />

      {/* Card 1: Audio Source & Playback Rules */}
      <StudioCard title="Audio Source & Playback Rules">
        <div className="space-y-4">
          {/* Monochrome YouTube Studio Audio Library Banner */}
          <div className="cf-recessed-surface flex flex-col justify-between gap-3 rounded-2xl p-4 sm:flex-row sm:items-center">
            <div className="flex min-w-0 items-start gap-3">
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-border bg-accent text-foreground">
                <Music className="h-4 w-4" />
              </div>
              <div className="min-w-0">
                <div className="text-xs font-semibold text-foreground">
                  YouTube Studio Audio Library
                </div>
                <p className="mt-0.5 text-[11px] text-muted-foreground">
                  Drop royalty-free MP3/WAV tracks into{' '}
                  <code className="font-mono text-foreground">
                    {music.local_music_dir || 'assets/music'}/
                  </code>{' '}
                  or Drive{' '}
                  <code className="font-mono text-foreground">
                    {music.drive_music_folder_name || 'Music'}/
                  </code>
                  .
                </p>
              </div>
            </div>
            <a
              href={YOUTUBE_AUDIO_LIBRARY_URL}
              target="_blank"
              rel="noopener noreferrer"
              data-testid="yt-audio-library-link"
              className="inline-flex shrink-0 items-center gap-1.5 rounded-full border border-border bg-accent px-3.5 py-2 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
            >
              <span>Open Audio Library</span>
              <ExternalLink className="h-3.5 w-3.5" />
            </a>
          </div>

          <div
            className={!music.enabled ? 'pointer-events-none space-y-4 opacity-45' : 'space-y-4'}
          >
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <div>
                <FieldLabel htmlFor="music-source-select">Track Lookup Source</FieldLabel>
                <StudioSelect<MusicSource>
                  id="music-source-select"
                  aria-label="Track Lookup Source"
                  value={music.source}
                  onChange={(source) => updateMusic({ source })}
                  options={MUSIC_SOURCES.map((src) => ({
                    value: src.id,
                    label: src.label,
                  }))}
                />
              </div>

              <div>
                <FieldLabel htmlFor="music-local-dir" hint="Gitignored MP3/WAV">
                  Local Music Directory
                </FieldLabel>
                <input
                  id="music-local-dir"
                  type="text"
                  value={music.local_music_dir}
                  onChange={(e) => updateMusic({ local_music_dir: e.target.value })}
                  className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                />
              </div>

              <div>
                <FieldLabel htmlFor="music-drive-folder" hint="DRIVE_MUSIC_FOLDER_ID">
                  Drive Music Folder
                </FieldLabel>
                <input
                  id="music-drive-folder"
                  type="text"
                  value={music.drive_music_folder_name}
                  onChange={(e) => updateMusic({ drive_music_folder_name: e.target.value })}
                  className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                />
              </div>
            </div>

            <div className="cf-recessed-surface rounded-2xl px-4 py-3">
              <ToggleSwitch
                id="music-loop-shorter"
                checked={music.loop_if_shorter}
                onChange={(loop_if_shorter) => updateMusic({ loop_if_shorter })}
                label="Loop Track If Shorter Than Clip"
                description="Wraps audio via FFmpeg -stream_loop -1 and trims cleanly to clip length."
              />
            </div>
          </div>
        </div>
      </StudioCard>

      {/* Card 2: Track Pool Manager */}
      <StudioCard
        title="Track Pool Manager"
        badge={`${activeCount}/${MAX_ACTIVE_POOL_TRACKS} active`}
        rightSlot={
          <div className="flex items-center gap-2">
            <TactileButton
              type="button"
              onClick={restoreDefaultTracks}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-accent px-3 py-1.5 text-[11px] font-medium text-[var(--cf-text-secondary)] transition-colors hover:border-[var(--cf-outline-strong)] hover:text-foreground"
            >
              <RotateCcw className="h-3 w-3" />
              Restore 6 Presets
            </TactileButton>
            <TactileButton
              type="button"
              data-testid="music-add-track-btn"
              spotlight
              onClick={addTrack}
              disabled={activeCount >= MAX_ACTIVE_POOL_TRACKS}
              className="inline-flex cursor-pointer items-center gap-1 rounded-full bg-primary px-3.5 py-1.5 text-[11px] font-semibold text-primary-foreground shadow-[0_0_16px_rgba(255,255,255,0.16)] transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <Plus className="h-3.5 w-3.5" />
              Add Track
            </TactileButton>
          </div>
        }
      >
        <div
          className={!music.enabled ? 'pointer-events-none space-y-5 opacity-45' : 'space-y-5'}
        >
          {/* Selection Mode */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="text-xs font-medium text-[var(--cf-text-secondary)]">
              Track Selection Mode
            </span>
            <SegmentedControl<MusicSelectionMode>
              aria-label="Track Selection Mode"
              size="sm"
              value={music.selection_mode}
              onChange={(selection_mode) => updateMusic({ selection_mode })}
              options={[
                {
                  value: 'auto_pool',
                  label: 'Auto-pick 1 from 4–6 pool',
                  testId: 'music-mode-auto_pool',
                },
                {
                  value: 'fixed',
                  label: 'Fixed single track',
                  testId: 'music-mode-fixed',
                },
              ]}
            />
          </div>

          {/* Strategy Cards OR Fixed Dropdown */}
          <AnimatePresence mode="wait" initial={false}>
          {music.selection_mode === 'auto_pool' ? (
            <motion.div
              key="music-mode-auto"
              initial={prefersReduced ? { opacity: 0 } : { opacity: 0, y: 6, filter: 'blur(3px)' }}
              animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
              exit={prefersReduced ? { opacity: 0 } : { opacity: 0, y: -4, filter: 'blur(2px)' }}
              transition={PANEL_TRANSITION}
              className="grid grid-cols-1 gap-3 md:grid-cols-3"
            >
              {MUSIC_POOL_STRATEGIES.map((strat) => {
                const Icon = STRATEGY_ICONS[strat.id];
                const selected = music.pool_strategy === strat.id;
                return (
                  <CircularSelectButton
                    key={strat.id}
                    selected={selected}
                    data-testid={`music-strategy-${strat.id}`}
                    onClick={() => updateMusic({ pool_strategy: strat.id })}
                    contentClassName="flex w-full items-start gap-2.5 text-left"
                    className={`cursor-pointer rounded-2xl border p-3.5 text-left transition-[border-color,box-shadow,color] duration-200 ${
                      selected
                        ? 'border-primary text-primary-foreground shadow-[0_0_20px_rgba(255,255,255,0.16)]'
                        : 'border-border bg-accent/80 text-foreground hover:border-[var(--cf-outline-strong)]'
                    }`}
                  >
                    <Icon className="mt-0.5 h-4 w-4 shrink-0" />
                    <div className="min-w-0">
                      <div className="text-xs font-semibold">{strat.label}</div>
                      <p
                        className={`mt-0.5 text-[11px] leading-snug transition-colors duration-200 ${
                          selected ? 'text-primary-foreground/80' : 'text-muted-foreground'
                        }`}
                      >
                        {strat.description}
                      </p>
                    </div>
                  </CircularSelectButton>
                );
              })}
            </motion.div>
          ) : (
            <motion.div
              key="music-mode-fixed"
              initial={prefersReduced ? { opacity: 0 } : { opacity: 0, y: 6, filter: 'blur(3px)' }}
              animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
              exit={prefersReduced ? { opacity: 0 } : { opacity: 0, y: -4, filter: 'blur(2px)' }}
              transition={PANEL_TRANSITION}
              className="cf-recessed-surface rounded-2xl p-4"
            >
              <FieldLabel htmlFor="music-fixed-track" hint="Pinned track for all clips">
                Fixed Single Track
              </FieldLabel>
              <StudioSelect
                id="music-fixed-track"
                aria-label="Fixed Single Track"
                value={fixedSelectedTrack?.id ?? ''}
                onChange={(fixed_track_id) => updateMusic({ fixed_track_id })}
                disabled={activeTracks.length === 0}
                placeholder="No enabled tracks in pool"
                options={
                  activeTracks.length === 0
                    ? [{ value: '', label: 'No enabled tracks in pool', disabled: true }]
                    : activeTracks.map((tr) => ({
                        value: tr.id,
                        label: `${tr.title} (${tr.filename || 'no filename'}) — ${tr.mood} / ${tr.energy}`,
                      }))
                }
              />
            </motion.div>
          )}
          </AnimatePresence>

          {/* Track Pool List */}
          <div className="space-y-2.5">
            <div className="flex items-center justify-between text-[11px] text-muted-foreground">
              <span>
                Pool Tracks (<RollingNumber value={activeCount} /> enabled of{' '}
                <RollingNumber value={music.tracks.length} /> slots · max {MAX_ACTIVE_POOL_TRACKS}{' '}
                active)
              </span>
              {activeCount >= MAX_ACTIVE_POOL_TRACKS && (
                <span className="font-mono text-[10px] text-foreground">Pool full (6/6 active)</span>
              )}
            </div>

            <AnimatePresence initial={false}>
            {music.tracks.map((track, idx) => {
              const isFixedSelected =
                music.selection_mode === 'fixed' &&
                (music.fixed_track_id === track.id ||
                  (!music.fixed_track_id && fixedSelectedTrack?.id === track.id));
              const canEnableMore = track.enabled || activeCount < MAX_ACTIVE_POOL_TRACKS;

              return (
                <motion.div
                  key={track.id}
                  layout={!prefersReduced}
                  initial={prefersReduced ? false : { opacity: 0, y: 6, scale: 0.98 }}
                  animate={{ opacity: track.enabled ? 1 : 0.55, y: 0, scale: 1 }}
                  exit={prefersReduced ? { opacity: 0 } : { opacity: 0, scale: 0.96, y: -4 }}
                  transition={SOFT_LAYOUT_SPRING}
                  data-testid={`music-track-row-${idx}`}
                  className={`grid grid-cols-1 gap-2.5 rounded-2xl border p-3 transition-colors md:grid-cols-12 md:items-center ${
                    track.enabled
                      ? isFixedSelected
                        ? 'border-[var(--cf-outline-strong)] bg-accent'
                        : 'border-border bg-accent/60'
                      : 'border-border/50 bg-accent/25'
                  }`}
                >
                  {/* Enable checkbox + Title */}
                  <div className="flex items-center gap-2.5 md:col-span-4">
                    <input
                      type="checkbox"
                      aria-label={`Enable ${track.title || track.id}`}
                      checked={track.enabled}
                      disabled={!canEnableMore}
                      onChange={(e) => updateTrack(idx, { enabled: e.target.checked })}
                      className="h-4 w-4 shrink-0 cursor-pointer accent-[var(--cf-primary)] disabled:cursor-not-allowed"
                    />
                    <div className="min-w-0 flex-1">
                      <input
                        type="text"
                        aria-label={`Track ${idx + 1} title`}
                        value={track.title}
                        onChange={(e) => updateTrack(idx, { title: e.target.value })}
                        placeholder="Track Title"
                        className="w-full rounded-full border border-border bg-background/60 px-3 py-1.5 text-xs font-medium text-foreground transition-colors outline-none focus:border-[var(--cf-outline-strong)]"
                      />
                    </div>
                  </div>

                  {/* Filename */}
                  <div className="md:col-span-4">
                    <input
                      type="text"
                      aria-label={`Track ${idx + 1} filename`}
                      value={track.filename}
                      onChange={(e) => updateTrack(idx, { filename: e.target.value })}
                      placeholder="song_name.mp3"
                      className="w-full rounded-full border border-border bg-background/60 px-3 py-1.5 font-mono text-[11px] text-foreground transition-colors outline-none focus:border-[var(--cf-outline-strong)]"
                    />
                  </div>

                  {/* Mood + Energy */}
                  <div className="grid grid-cols-2 gap-2 md:col-span-3">
                    <StudioSelect<MusicMood>
                      aria-label={`Track ${idx + 1} mood`}
                      size="sm"
                      value={track.mood}
                      onChange={(mood) => updateTrack(idx, { mood })}
                      className="bg-background/60 px-2.5 text-[11px]"
                      options={MUSIC_MOODS.map((m) => ({ value: m.id, label: m.label }))}
                    />
                    <StudioSelect<MusicEnergy>
                      aria-label={`Track ${idx + 1} energy`}
                      size="sm"
                      value={track.energy}
                      onChange={(energy) => updateTrack(idx, { energy })}
                      className="bg-background/60 px-2.5 text-[11px]"
                      options={MUSIC_ENERGIES.map((en) => ({ value: en.id, label: en.label }))}
                    />
                  </div>

                  {/* Pin (when fixed) + Remove */}
                  <div className="flex items-center justify-end gap-1.5 md:col-span-1">
                    {music.selection_mode === 'fixed' && track.enabled && (
                      <motion.button
                        type="button"
                        whileTap={!prefersReduced ? { scale: 0.92 } : undefined}
                        transition={TACTILE_PRESS_SPRING}
                        onClick={() => updateMusic({ fixed_track_id: track.id })}
                        title="Use as fixed track"
                        className={`cursor-pointer rounded-full px-2.5 py-1 text-[10px] font-semibold transition-colors ${
                          isFixedSelected
                            ? 'bg-primary text-primary-foreground'
                            : 'border border-border bg-background text-muted-foreground hover:text-foreground'
                        }`}
                      >
                        {isFixedSelected ? 'Pin' : 'Use'}
                      </motion.button>
                    )}
                    <motion.button
                      type="button"
                      whileTap={!prefersReduced ? { scale: 0.88 } : undefined}
                      transition={TACTILE_PRESS_SPRING}
                      aria-label={`Remove ${track.title || track.id}`}
                      onClick={() => removeTrack(idx)}
                      className="cursor-pointer rounded-full p-1.5 text-muted-foreground transition-colors hover:bg-background hover:text-foreground"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </motion.button>
                  </div>
                </motion.div>
              );
            })}
            </AnimatePresence>
          </div>
        </div>
      </StudioCard>

      {/* Card 3: Volume & Smart Ducking + Local Browser Audition */}
      <StudioCard
        title="Volume & Smart Ducking"
        rightSlot={
          <SegmentedControl<MusicVolumeMode>
            aria-label="Volume Mode"
            size="sm"
            value={music.volume_mode}
            onChange={(volume_mode) => updateMusic({ volume_mode })}
            options={[
              {
                value: 'auto',
                label: 'Auto Ducking',
                testId: 'music-vol-mode-auto',
              },
              {
                value: 'manual',
                label: 'Manual',
                testId: 'music-vol-mode-manual',
              },
            ]}
          />
        }
      >
        <div
          className={!music.enabled ? 'pointer-events-none space-y-5 opacity-45' : 'space-y-5'}
        >
          {music.volume_mode === 'manual' ? (
            <div className="cf-recessed-surface grid grid-cols-1 gap-5 rounded-2xl p-4 sm:grid-cols-2">
              <SliderField
                id="music-manual-volume"
                label="Music Volume"
                value={Math.round(music.manual_volume * 100)}
                min={0}
                max={100}
                step={1}
                displayValue={`${Math.round(music.manual_volume * 100)}%`}
                hint="Relative background bed gain."
                onChange={(pct) => updateMusic({ manual_volume: Number((pct / 100).toFixed(2)) })}
              />

              <SliderField
                id="music-voice-volume"
                label="Original Voice Volume"
                value={Math.round(music.voice_volume * 100)}
                min={0}
                max={150}
                step={5}
                displayValue={`${Math.round(music.voice_volume * 100)}%`}
                hint="Creator vocal gain scale."
                onChange={(pct) => updateMusic({ voice_volume: Number((pct / 100).toFixed(2)) })}
              />

              <SliderField
                id="music-fade-in"
                label="Fade In"
                value={music.fade_in_seconds}
                min={0}
                max={3}
                step={0.1}
                displayValue={`${music.fade_in_seconds.toFixed(1)}s`}
                onChange={(fade_in_seconds) => updateMusic({ fade_in_seconds })}
              />

              <SliderField
                id="music-fade-out"
                label="Fade Out"
                value={music.fade_out_seconds}
                min={0}
                max={3}
                step={0.1}
                displayValue={`${music.fade_out_seconds.toFixed(1)}s`}
                onChange={(fade_out_seconds) => updateMusic({ fade_out_seconds })}
              />
            </div>
          ) : (
            <div className="space-y-4">
              {/* Strictly Monochrome Speech-Ducking Visualizer */}
              <div className="cf-recessed-surface rounded-2xl p-4">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-[11px]">
                  <span className="inline-flex items-center gap-1.5 font-semibold text-foreground">
                    <AudioLines className="h-3.5 w-3.5" />
                    Live Speech-Ducking Envelope
                  </span>
                  <div className="flex items-center gap-3 font-mono text-[10px] tabular-nums text-[var(--cf-text-secondary)]">
                    <span>Under Speech: {music.auto_duck_level_db.toFixed(1)} dB</span>
                    <span>Pause Bed: {music.auto_normal_level_db.toFixed(1)} dB</span>
                  </div>
                </div>

                <div className="grid grid-cols-12 items-end gap-1.5 rounded-xl border border-border/70 bg-background/60 px-3 py-3">
                  {[
                    { talk: true, hVoice: 78, hMusic: 24 },
                    { talk: true, hVoice: 90, hMusic: 22 },
                    { talk: true, hVoice: 70, hMusic: 26 },
                    { talk: false, hVoice: 10, hMusic: 62 },
                    { talk: false, hVoice: 8, hMusic: 68 },
                    { talk: false, hVoice: 12, hMusic: 66 },
                    { talk: true, hVoice: 84, hMusic: 22 },
                    { talk: true, hVoice: 94, hMusic: 20 },
                    { talk: true, hVoice: 76, hMusic: 24 },
                    { talk: false, hVoice: 9, hMusic: 64 },
                    { talk: false, hVoice: 11, hMusic: 68 },
                    { talk: true, hVoice: 80, hMusic: 22 },
                  ].map((col, idx) => (
                    <div key={idx} className="flex h-12 items-end gap-0.5">
                      <div
                        title={col.talk ? 'Creator speaking' : 'Pause'}
                        style={{ height: `${col.hVoice}%` }}
                        className={`flex-1 rounded-t-sm transition-all ${
                          col.talk ? 'bg-foreground/85' : 'bg-muted-foreground/25'
                        }`}
                      />
                      <div
                        title={col.talk ? 'Music ducked' : 'Music normal'}
                        style={{ height: `${col.hMusic}%` }}
                        className={`flex-1 rounded-t-sm transition-all ${
                          col.talk ? 'bg-foreground/30' : 'bg-foreground/65'
                        }`}
                      />
                    </div>
                  ))}
                </div>

                <div className="mt-2 flex items-center justify-between text-[10px] text-muted-foreground">
                  <span className="flex items-center gap-3">
                    <span className="inline-flex items-center gap-1.5">
                      <span className="inline-block h-2 w-2 rounded-xs bg-foreground/85" />
                      Creator Speech
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span className="inline-block h-2 w-2 rounded-xs bg-foreground/45" />
                      Music Level
                    </span>
                  </span>
                  <span className="font-mono">FFmpeg loudnorm + sidechaincompress</span>
                </div>
              </div>

              {/* 3 Monochrome Ducking Presets */}
              <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                {AUTO_DUCK_PRESETS.map((preset) => {
                  const selected = activeDuckPreset === preset.id;
                  return (
                    <CircularSelectButton
                      key={preset.id}
                      selected={selected}
                      data-testid={`music-duck-preset-${preset.id}`}
                      onClick={() =>
                        updateMusic({
                          auto_duck_level_db: preset.duckDb,
                          auto_normal_level_db: preset.normalDb,
                        })
                      }
                      contentClassName="block w-full text-left"
                      className={`cursor-pointer rounded-2xl border p-3.5 text-left transition-[border-color,box-shadow,color] duration-200 ${
                        selected
                          ? 'border-primary text-primary-foreground shadow-[0_0_20px_rgba(255,255,255,0.16)]'
                          : 'border-border bg-accent/80 text-foreground hover:border-[var(--cf-outline-strong)]'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold">{preset.label}</span>
                        <span
                          className={`font-mono text-[10px] transition-colors duration-200 ${
                            selected ? 'text-primary-foreground/80' : 'text-muted-foreground'
                          }`}
                        >
                          {preset.duckDb}/{preset.normalDb}dB
                        </span>
                      </div>
                      <p
                        className={`mt-1 text-[11px] leading-snug transition-colors duration-200 ${
                          selected ? 'text-primary-foreground/80' : 'text-muted-foreground'
                        }`}
                      >
                        {preset.description}
                      </p>
                    </CircularSelectButton>
                  );
                })}
              </div>

              <div className="grid grid-cols-1 gap-4 pt-1 sm:grid-cols-3">
                <SliderField
                  id="music-auto-voice-volume"
                  label="Original Voice"
                  value={Math.round(music.voice_volume * 100)}
                  min={0}
                  max={150}
                  step={5}
                  displayValue={`${Math.round(music.voice_volume * 100)}%`}
                  onChange={(pct) => updateMusic({ voice_volume: Number((pct / 100).toFixed(2)) })}
                />
                <SliderField
                  id="music-auto-fade-in"
                  label="Fade In"
                  value={music.fade_in_seconds}
                  min={0}
                  max={3}
                  step={0.1}
                  displayValue={`${music.fade_in_seconds.toFixed(1)}s`}
                  onChange={(fade_in_seconds) => updateMusic({ fade_in_seconds })}
                />
                <SliderField
                  id="music-auto-fade-out"
                  label="Fade Out"
                  value={music.fade_out_seconds}
                  min={0}
                  max={3}
                  step={0.1}
                  displayValue={`${music.fade_out_seconds.toFixed(1)}s`}
                  onChange={(fade_out_seconds) => updateMusic({ fade_out_seconds })}
                />
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <SliderField
                  id="music-duck-level-db"
                  label="Duck Floor (Under Speech)"
                  value={music.auto_duck_level_db}
                  min={-30}
                  max={-6}
                  step={0.5}
                  displayValue={`${music.auto_duck_level_db.toFixed(1)} dB`}
                  onChange={(auto_duck_level_db) => updateMusic({ auto_duck_level_db })}
                />
                <SliderField
                  id="music-normal-level-db"
                  label="Bed Level (During Pauses)"
                  value={music.auto_normal_level_db}
                  min={-24}
                  max={-3}
                  step={0.5}
                  displayValue={`${music.auto_normal_level_db.toFixed(1)} dB`}
                  onChange={(auto_normal_level_db) => updateMusic({ auto_normal_level_db })}
                />
              </div>
            </div>
          )}

          {/* Local Browser Audio Audition */}
          <div className="cf-recessed-surface rounded-2xl border border-dashed border-[var(--cf-outline-strong)]/60 p-4">
            <input
              ref={audioInputRef}
              type="file"
              accept=".mp3,.wav,.m4a,.ogg,audio/*"
              onChange={handleAuditionFileChange}
              className="hidden"
            />
            <audio
              ref={audioElRef}
              src={toSafeBlobAudioSrc(auditionUrl)}
              loop
              onEnded={() => setIsAuditionPlaying(false)}
            />
            <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
              <div className="min-w-0">
                <div className="text-xs font-semibold text-foreground">
                  Local Browser Audition (No Upload)
                </div>
                <p className="truncate text-[11px] text-muted-foreground">
                  {auditionName
                    ? `Loaded "${auditionName}" — live playback gain ${Math.round(
                        effectivePreviewGain * 100,
                      )}%`
                    : 'Pick any local .mp3 / .wav file to test volume & ducking live.'}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <TactileButton
                  type="button"
                  onClick={() => audioInputRef.current?.click()}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-accent px-3.5 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
                >
                  <FolderOpen className="h-3.5 w-3.5" />
                  {auditionUrl ? 'Change File' : 'Pick Local .mp3'}
                </TactileButton>
                {auditionUrl && (
                  <>
                    <TactileButton
                      type="button"
                      spotlight
                      onClick={toggleAuditionPlayback}
                      className="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-primary px-3.5 py-1.5 text-xs font-semibold text-primary-foreground"
                    >
                      <AnimatePresence mode="wait" initial={false}>
                        {isAuditionPlaying ? (
                          <motion.span
                            key="aud-pause"
                            initial={{ opacity: 0, scale: 0.7 }}
                            animate={{ opacity: 1, scale: 1 }}
                            exit={{ opacity: 0, scale: 0.7 }}
                            transition={{ duration: 0.12 }}
                            className="inline-flex items-center gap-1.5"
                          >
                            <Pause className="h-3.5 w-3.5" />
                            Pause
                          </motion.span>
                        ) : (
                          <motion.span
                            key="aud-play"
                            initial={{ opacity: 0, scale: 0.7 }}
                            animate={{ opacity: 1, scale: 1 }}
                            exit={{ opacity: 0, scale: 0.7 }}
                            transition={{ duration: 0.12 }}
                            className="inline-flex items-center gap-1.5"
                          >
                            <Play className="h-3.5 w-3.5" />
                            Play
                          </motion.span>
                        )}
                      </AnimatePresence>
                    </TactileButton>
                    {music.volume_mode === 'auto' && (
                      <CircularSelectButton
                        selected={simulateSpeechDuck}
                        onClick={() => setSimulateSpeechDuck((v) => !v)}
                        className={`cursor-pointer rounded-full border px-3 py-1.5 text-[11px] font-medium transition-[border-color,box-shadow,color] duration-200 ${
                          simulateSpeechDuck
                            ? 'border-primary text-primary-foreground shadow-sm'
                            : 'border-border bg-accent text-[var(--cf-text-secondary)] hover:text-foreground'
                        }`}
                      >
                        {simulateSpeechDuck ? 'Speech Duck: ON' : 'Simulate Speech Duck'}
                      </CircularSelectButton>
                    )}
                  </>
                )}
              </div>
            </div>
          </div>
        </div>
      </StudioCard>
    </div>
  );
}
