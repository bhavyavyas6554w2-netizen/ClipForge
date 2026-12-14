import { useEffect, useMemo, useRef, useState, type ChangeEvent } from 'react';
import {
  AudioLines,
  ExternalLink,
  FolderOpen,
  Music,
  Pause,
  Play,
  Plus,
  Repeat,
  Shuffle,
  Trash2,
  Volume2,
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
import { SegmentedControl } from '../ui/SegmentedControl';
import { FieldLabel, SliderField, StudioCard, ToggleSwitch } from '../ui/StudioControls';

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

export function MusicPanel({ config, onChange }: MusicPanelProps) {
  const { music } = config.editor;
  const activeTracks = useMemo(() => music.tracks.filter((t) => t.enabled), [music.tracks]);
  const activeCount = activeTracks.length;

  // Local in-browser audition preview state (never uploaded anywhere)
  const audioInputRef = useRef<HTMLInputElement>(null);
  const audioElRef = useRef<HTMLAudioElement | null>(null);
  const [auditionUrl, setAuditionUrl] = useState<string | null>(null);
  const [auditionName, setAuditionName] = useState<string>('');
  const [isAuditionPlaying, setIsAuditionPlaying] = useState(false);
  const [simulateSpeechDuck, setSimulateSpeechDuck] = useState(false);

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
      return {
        ...prev,
        editor: {
          ...prev.editor,
          music: { ...prev.editor.music, tracks: nextTracks },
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
        mood: 'gaming',
        energy: 'medium',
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
    updateMusic({
      tracks: DEFAULT_MUSIC_TRACKS.map((t) => ({ ...t })),
      fixed_track_id: music.fixed_track_id || 'track_01',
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
      {/* Card 1: Master Toggle & YouTube Studio Audio Library Source */}
      <StudioCard
        title="Background Music & YouTube Studio Audio Library"
        description="Royalty-free background soundtrack mixed into 9:16 renders with speech-aware ducking or manual balance."
        badge={
          music.enabled
            ? music.volume_mode === 'auto'
              ? 'Auto Duck'
              : `Manual ${Math.round(music.manual_volume * 100)}%`
            : 'disabled'
        }
        rightSlot={
          <ToggleSwitch
            id="music-enabled"
            checked={music.enabled}
            onChange={(enabled) => updateMusic({ enabled })}
            label="Enable Background Music"
          />
        }
      >
        <div className="space-y-4">
          {/* Quick link banner */}
          <div className="flex flex-col justify-between gap-3 rounded-xl border border-amber-400/25 bg-amber-400/[0.06] p-3.5 sm:flex-row sm:items-center">
            <div className="flex min-w-0 items-start gap-2.5">
              <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-amber-400/15 text-amber-300">
                <Music className="h-4 w-4" />
              </div>
              <div className="min-w-0">
                <div className="text-xs font-semibold text-foreground">
                  YouTube Studio Audio Library
                </div>
                <p className="text-[11px] text-muted-foreground">
                  Download royalty-free tracks there and drop your MP3/WAV files into{' '}
                  <code className="text-zinc-200">{music.local_music_dir || 'assets/music'}/</code>{' '}
                  or Google Drive <code className="text-zinc-200">{music.drive_music_folder_name || 'Music'}/</code>.
                </p>
              </div>
            </div>
            <a
              href={YOUTUBE_AUDIO_LIBRARY_URL}
              target="_blank"
              rel="noopener noreferrer"
              data-testid="yt-audio-library-link"
              className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-amber-400/40 bg-amber-400/15 px-3 py-2 text-xs font-semibold text-amber-200 transition-colors hover:bg-amber-400/25"
            >
              Open Audio Library
              <ExternalLink className="h-3.5 w-3.5" />
            </a>
          </div>

          <div
            className={!music.enabled ? 'pointer-events-none space-y-4 opacity-45' : 'space-y-4'}
          >
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <div>
                <FieldLabel htmlFor="music-source-select">Track Lookup Source</FieldLabel>
                <select
                  id="music-source-select"
                  value={music.source}
                  onChange={(e) => updateMusic({ source: e.target.value as MusicSource })}
                  className="w-full rounded-lg border border-border bg-muted px-3 py-2 text-xs text-foreground outline-none focus:border-primary"
                >
                  {MUSIC_SOURCES.map((src) => (
                    <option key={src.id} value={src.id}>
                      {src.label}
                    </option>
                  ))}
                </select>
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
                  className="w-full rounded-lg border border-border bg-muted px-3 py-2 font-mono text-xs text-foreground outline-none focus:border-primary"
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
                  className="w-full rounded-lg border border-border bg-muted px-3 py-2 font-mono text-xs text-foreground outline-none focus:border-primary"
                />
              </div>
            </div>

            <div className="rounded-xl border border-border/70 bg-muted/25 px-4 py-3">
              <ToggleSwitch
                id="music-loop-shorter"
                checked={music.loop_if_shorter}
                onChange={(loop_if_shorter) => updateMusic({ loop_if_shorter })}
                label="Loop Track If Shorter Than Clip"
                description="Passes -stream_loop -1 to FFmpeg and trims cleanly to exact clip duration."
              />
            </div>
          </div>
        </div>
      </StudioCard>

      {/* Card 2: 4–6 Track Pool Manager */}
      <StudioCard
        title="4–6 Track Pool Manager & Selection Mode"
        description="Enable 4 to 6 tracks for auto-rotation or pin a single track. Missing files on disk/Drive log a warning and render safely."
        badge={`${activeCount}/${MAX_ACTIVE_POOL_TRACKS} active`}
        rightSlot={
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={restoreDefaultTracks}
              className="cursor-pointer rounded-lg border border-border bg-muted px-2.5 py-1.5 text-[11px] font-medium text-slate-300 hover:border-primary/50 hover:text-foreground"
            >
              Restore 6 Presets
            </button>
            <button
              type="button"
              data-testid="music-add-track-btn"
              disabled={activeCount >= MAX_ACTIVE_POOL_TRACKS}
              onClick={addTrack}
              title={
                activeCount >= MAX_ACTIVE_POOL_TRACKS
                  ? 'Maximum 6 active pool tracks reached'
                  : 'Add track slot'
              }
              className="inline-flex cursor-pointer items-center gap-1 rounded-lg bg-primary px-2.5 py-1.5 text-[11px] font-semibold text-primary-foreground transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-45"
            >
              <Plus className="h-3.5 w-3.5" />
              Add Track
            </button>
          </div>
        }
      >
        <div className={!music.enabled ? 'pointer-events-none space-y-5 opacity-45' : 'space-y-5'}>
          {/* Selection Mode */}
          <div className="flex flex-col gap-3 rounded-xl border border-border/70 bg-muted/25 p-4 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <div className="text-xs font-semibold text-foreground">Track Selection Mode</div>
              <p className="text-[11px] text-muted-foreground">
                Pick 1 track automatically from your enabled 4–6 pool or lock to a single track.
              </p>
            </div>
            <SegmentedControl<MusicSelectionMode>
              size="sm"
              aria-label="Music selection mode"
              value={music.selection_mode}
              onChange={(selection_mode) => {
                if (selection_mode === 'fixed' && !music.fixed_track_id && activeTracks[0]) {
                  updateMusic({ selection_mode, fixed_track_id: activeTracks[0].id });
                } else {
                  updateMusic({ selection_mode });
                }
              }}
              options={[
                {
                  value: 'auto_pool',
                  label: 'Auto-pick 1 from 4–6 pool',
                  testId: 'music-mode-auto-pool',
                },
                {
                  value: 'fixed',
                  label: 'Fixed single track',
                  testId: 'music-mode-fixed',
                },
              ]}
            />
          </div>

          {/* Strategy selector or Fixed track picker */}
          {music.selection_mode === 'auto_pool' ? (
            <div>
              <FieldLabel hint="History persisted in temp/music_history.json">
                Auto-Pool Strategy
              </FieldLabel>
              <div className="grid grid-cols-1 gap-2.5 md:grid-cols-3">
                {MUSIC_POOL_STRATEGIES.map((strat) => {
                  const Icon = STRATEGY_ICONS[strat.id];
                  const selected = music.pool_strategy === strat.id;
                  return (
                    <button
                      key={strat.id}
                      type="button"
                      data-testid={`music-strategy-${strat.id}`}
                      onClick={() => updateMusic({ pool_strategy: strat.id })}
                      className={`flex cursor-pointer items-start gap-2.5 rounded-xl border p-3 text-left transition-all ${
                        selected
                          ? 'border-primary bg-primary/10 ring-1 ring-primary/40'
                          : 'border-border bg-muted/40 hover:border-slate-500'
                      }`}
                    >
                      <Icon
                        className={`mt-0.5 h-4 w-4 shrink-0 ${
                          selected ? 'text-primary' : 'text-muted-foreground'
                        }`}
                      />
                      <div className="min-w-0">
                        <div className="text-xs font-semibold text-foreground">{strat.label}</div>
                        <p className="mt-0.5 text-[11px] leading-snug text-muted-foreground">
                          {strat.description}
                        </p>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          ) : (
            <div className="rounded-xl border border-border/70 bg-muted/25 p-4">
              <FieldLabel htmlFor="music-fixed-track" hint="Pinned track for all clips">
                Fixed Single Track
              </FieldLabel>
              <select
                id="music-fixed-track"
                value={fixedSelectedTrack?.id ?? ''}
                onChange={(e) => updateMusic({ fixed_track_id: e.target.value })}
                className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs text-foreground outline-none focus:border-primary"
              >
                {activeTracks.length === 0 && <option value="">No enabled tracks in pool</option>}
                {activeTracks.map((tr) => (
                  <option key={tr.id} value={tr.id}>
                    {tr.title} ({tr.filename || 'no filename'}) — {tr.mood} / {tr.energy}
                  </option>
                ))}
              </select>
            </div>
          )}

          {/* Track Pool List */}
          <div className="space-y-2.5">
            <div className="flex items-center justify-between text-[11px] text-muted-foreground">
              <span>
                Pool Tracks ({activeCount} enabled of {music.tracks.length} slots — max{' '}
                {MAX_ACTIVE_POOL_TRACKS} active)
              </span>
              {activeCount >= MAX_ACTIVE_POOL_TRACKS && (
                <span className="text-amber-300">Pool full (6/6 active)</span>
              )}
            </div>

            {music.tracks.map((track, idx) => {
              const isFixedSelected =
                music.selection_mode === 'fixed' &&
                (music.fixed_track_id === track.id ||
                  (!music.fixed_track_id && fixedSelectedTrack?.id === track.id));
              const canEnableMore = track.enabled || activeCount < MAX_ACTIVE_POOL_TRACKS;

              return (
                <div
                  key={`${track.id}-${idx}`}
                  data-testid={`music-track-row-${idx}`}
                  className={`grid grid-cols-1 gap-2.5 rounded-xl border p-3 transition-colors md:grid-cols-12 md:items-center ${
                    track.enabled
                      ? isFixedSelected
                        ? 'border-primary/70 bg-primary/10'
                        : 'border-border/90 bg-muted/50'
                      : 'border-border/40 bg-background/40 opacity-60'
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
                      className="h-4 w-4 shrink-0 cursor-pointer accent-amber-400 disabled:cursor-not-allowed"
                    />
                    <div className="min-w-0 flex-1">
                      <input
                        type="text"
                        aria-label={`Track ${idx + 1} title`}
                        value={track.title}
                        onChange={(e) => updateTrack(idx, { title: e.target.value })}
                        placeholder="Track Title"
                        className="w-full rounded-md border border-border/70 bg-background/80 px-2.5 py-1.5 text-xs font-medium text-foreground outline-none focus:border-primary"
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
                      className="w-full rounded-md border border-border/70 bg-background/80 px-2.5 py-1.5 font-mono text-[11px] text-slate-200 outline-none focus:border-primary"
                    />
                  </div>

                  {/* Mood + Energy */}
                  <div className="grid grid-cols-2 gap-2 md:col-span-3">
                    <select
                      aria-label={`Track ${idx + 1} mood`}
                      value={track.mood}
                      onChange={(e) => updateTrack(idx, { mood: e.target.value as MusicMood })}
                      className="w-full rounded-md border border-border/70 bg-background/80 px-2 py-1.5 text-[11px] text-foreground outline-none focus:border-primary"
                    >
                      {MUSIC_MOODS.map((m) => (
                        <option key={m.id} value={m.id}>
                          {m.label}
                        </option>
                      ))}
                    </select>
                    <select
                      aria-label={`Track ${idx + 1} energy`}
                      value={track.energy}
                      onChange={(e) => updateTrack(idx, { energy: e.target.value as MusicEnergy })}
                      className="w-full rounded-md border border-border/70 bg-background/80 px-2 py-1.5 text-[11px] text-foreground outline-none focus:border-primary"
                    >
                      {MUSIC_ENERGIES.map((en) => (
                        <option key={en.id} value={en.id}>
                          {en.label}
                        </option>
                      ))}
                    </select>
                  </div>

                  {/* Pin (when fixed) + Remove */}
                  <div className="flex items-center justify-end gap-1.5 md:col-span-1">
                    {music.selection_mode === 'fixed' && track.enabled && (
                      <button
                        type="button"
                        onClick={() => updateMusic({ fixed_track_id: track.id })}
                        title="Use as fixed track"
                        className={`cursor-pointer rounded-md px-2 py-1 text-[10px] font-semibold ${
                          isFixedSelected
                            ? 'bg-primary text-primary-foreground'
                            : 'border border-border bg-background text-muted-foreground hover:text-foreground'
                        }`}
                      >
                        {isFixedSelected ? 'Pin' : 'Use'}
                      </button>
                    )}
                    <button
                      type="button"
                      aria-label={`Remove ${track.title || track.id}`}
                      onClick={() => removeTrack(idx)}
                      className="cursor-pointer rounded-md p-1.5 text-muted-foreground transition-colors hover:bg-red-500/15 hover:text-red-300"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </StudioCard>

      {/* Card 3: Volume Control (Auto Smart Ducking vs Manual) & Browser Audition */}
      <StudioCard
        title="Volume Control & Smart Speech Ducking"
        description="Switch between speech-triggered FFmpeg sidechaincompress ducking (Auto) or exact percentage sliders (Manual)."
        badge={
          music.volume_mode === 'auto'
            ? `Auto (${music.auto_duck_level_db}dB / ${music.auto_normal_level_db}dB)`
            : `Manual ${Math.round(music.manual_volume * 100)}%`
        }
      >
        <div className={!music.enabled ? 'pointer-events-none space-y-5 opacity-45' : 'space-y-5'}>
          {/* Segmented Mode Switch */}
          <div className="flex flex-col gap-3 rounded-xl border border-border/70 bg-muted/25 p-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-center gap-2.5">
              <Volume2 className="h-4 w-4 text-primary" />
              <div>
                <div className="text-xs font-semibold text-foreground">Volume Mode</div>
                <p className="text-[11px] text-muted-foreground">
                  {music.volume_mode === 'auto'
                    ? 'Music drops softly when the creator speaks and rises during pauses.'
                    : 'Fixed music gain & voice mix balance across the entire clip.'}
                </p>
              </div>
            </div>
            <SegmentedControl<MusicVolumeMode>
              size="sm"
              aria-label="Music volume mode"
              value={music.volume_mode}
              onChange={(volume_mode) => updateMusic({ volume_mode })}
              options={[
                {
                  value: 'auto',
                  label: 'Auto (Smart Ducking)',
                  testId: 'music-vol-mode-auto',
                },
                {
                  value: 'manual',
                  label: 'Manual',
                  testId: 'music-vol-mode-manual',
                },
              ]}
            />
          </div>

          {music.volume_mode === 'manual' ? (
            /* Manual Mode Sliders */
            <div className="space-y-5 rounded-xl border border-border/70 bg-muted/25 p-4">
              <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
                <SliderField
                  id="music-manual-volume"
                  label="Music Volume (0% – 100%)"
                  value={Math.round(music.manual_volume * 100)}
                  min={0}
                  max={100}
                  step={1}
                  displayValue={`${Math.round(music.manual_volume * 100)}% (${music.manual_volume.toFixed(
                    2,
                  )})`}
                  hint="Increase or decrease song volume relative to voice."
                  onChange={(pct) => updateMusic({ manual_volume: Number((pct / 100).toFixed(2)) })}
                />

                <SliderField
                  id="music-voice-volume"
                  label="Original Voice Volume (0% – 150%)"
                  value={Math.round(music.voice_volume * 100)}
                  min={0}
                  max={150}
                  step={5}
                  displayValue={`${Math.round(music.voice_volume * 100)}% (${music.voice_volume.toFixed(
                    2,
                  )})`}
                  hint="Original clip commentary/gameplay audio scale."
                  onChange={(pct) => updateMusic({ voice_volume: Number((pct / 100).toFixed(2)) })}
                />

                <SliderField
                  id="music-fade-in"
                  label="Fade In (seconds)"
                  value={music.fade_in_seconds}
                  min={0}
                  max={3}
                  step={0.1}
                  displayValue={`${music.fade_in_seconds.toFixed(1)}s`}
                  onChange={(fade_in_seconds) => updateMusic({ fade_in_seconds })}
                />

                <SliderField
                  id="music-fade-out"
                  label="Fade Out (seconds)"
                  value={music.fade_out_seconds}
                  min={0}
                  max={3}
                  step={0.1}
                  displayValue={`${music.fade_out_seconds.toFixed(1)}s`}
                  onChange={(fade_out_seconds) => updateMusic({ fade_out_seconds })}
                />
              </div>
            </div>
          ) : (
            /* Auto Smart Ducking Mode Visualizer & Presets */
            <div className="space-y-4 rounded-xl border border-border/70 bg-muted/25 p-4">
              {/* Visual Speech-Ducking Indicator */}
              <div className="rounded-xl border border-white/[0.08] bg-[#090b10] p-3.5">
                <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2 text-[11px]">
                  <span className="inline-flex items-center gap-1.5 font-semibold text-zinc-100">
                    <AudioLines className="h-3.5 w-3.5 text-amber-400" />
                    Live Speech-Ducking Envelope Preview
                  </span>
                  <div className="flex items-center gap-3 font-mono text-[10px]">
                    <span className="text-sky-300">
                      Under Speech: {music.auto_duck_level_db.toFixed(1)} dB
                    </span>
                    <span className="text-amber-300">
                      During Pauses: {music.auto_normal_level_db.toFixed(1)} dB
                    </span>
                  </div>
                </div>

                {/* Envelope bar diagram showing speech peaks vs ducked music */}
                <div className="grid grid-cols-12 items-end gap-1 rounded-lg border border-white/[0.05] bg-black/40 px-2.5 py-3">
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
                    <div key={idx} className="flex h-14 items-end gap-0.5">
                      <div
                        title={col.talk ? 'Creator speaking' : 'Pause'}
                        style={{ height: `${col.hVoice}%` }}
                        className={`flex-1 rounded-t-xs transition-all ${
                          col.talk ? 'bg-sky-400/80' : 'bg-zinc-700/50'
                        }`}
                      />
                      <div
                        title={col.talk ? 'Music ducked' : 'Music normal'}
                        style={{ height: `${col.hMusic}%` }}
                        className={`flex-1 rounded-t-xs transition-all ${
                          col.talk ? 'bg-amber-400/45' : 'bg-amber-400/90'
                        }`}
                      />
                    </div>
                  ))}
                </div>
                <div className="mt-2 flex items-center justify-between text-[10px] text-muted-foreground">
                  <span className="flex items-center gap-3">
                    <span className="inline-flex items-center gap-1">
                      <span className="inline-block h-2 w-2 rounded-xs bg-sky-400/80" /> Creator
                      Speech
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <span className="inline-block h-2 w-2 rounded-xs bg-amber-400/90" /> Music
                      Level
                    </span>
                  </span>
                  <span>FFmpeg loudnorm + sidechaincompress</span>
                </div>
              </div>

              {/* Subtle / Balanced / Energetic Ducking Presets */}
              <div>
                <FieldLabel hint="Fine-tune ducking depth">Ducking Intensity Preset</FieldLabel>
                <div className="grid grid-cols-1 gap-2.5 md:grid-cols-3">
                  {AUTO_DUCK_PRESETS.map((preset) => {
                    const selected = activeDuckPreset === preset.id;
                    return (
                      <button
                        key={preset.id}
                        type="button"
                        data-testid={`music-duck-preset-${preset.id}`}
                        onClick={() =>
                          updateMusic({
                            auto_duck_level_db: preset.duckDb,
                            auto_normal_level_db: preset.normalDb,
                          })
                        }
                        className={`cursor-pointer rounded-xl border p-3 text-left transition-all ${
                          selected
                            ? 'border-primary bg-primary/10 ring-1 ring-primary/40'
                            : 'border-border bg-background/60 hover:border-slate-500'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-semibold text-foreground">
                            {preset.label}
                          </span>
                          <span className="font-mono text-[10px] text-primary">
                            {preset.duckDb}dB / {preset.normalDb}dB
                          </span>
                        </div>
                        <p className="mt-1 text-[11px] leading-snug text-muted-foreground">
                          {preset.description}
                        </p>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="grid grid-cols-1 gap-4 pt-1 md:grid-cols-3">
                <SliderField
                  id="music-auto-voice-volume"
                  label="Original Voice Volume"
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
            </div>
          )}

          {/* Optional Local Browser Audio Audition */}
          <div className="rounded-xl border border-dashed border-border/80 bg-background/50 p-4">
            <input
              ref={audioInputRef}
              type="file"
              accept=".mp3,.wav,.m4a,.ogg,audio/*"
              onChange={handleAuditionFileChange}
              className="hidden"
            />
            <audio
              ref={audioElRef}
              src={auditionUrl ?? undefined}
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
                    : 'Pick any local .mp3 / .wav file to test volume & ducking live in your browser.'}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => audioInputRef.current?.click()}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-border bg-muted px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-primary/50"
                >
                  <FolderOpen className="h-3.5 w-3.5" />
                  {auditionUrl ? 'Change File' : 'Pick Local .mp3'}
                </button>
                {auditionUrl && (
                  <>
                    <button
                      type="button"
                      onClick={toggleAuditionPlayback}
                      className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 text-xs font-semibold text-primary-foreground"
                    >
                      {isAuditionPlaying ? (
                        <>
                          <Pause className="h-3.5 w-3.5" />
                          Pause
                        </>
                      ) : (
                        <>
                          <Play className="h-3.5 w-3.5" />
                          Play
                        </>
                      )}
                    </button>
                    {music.volume_mode === 'auto' && (
                      <button
                        type="button"
                        onClick={() => setSimulateSpeechDuck((v) => !v)}
                        className={`cursor-pointer rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition-colors ${
                          simulateSpeechDuck
                            ? 'border-sky-400/50 bg-sky-400/15 text-sky-200'
                            : 'border-border bg-muted text-muted-foreground hover:text-foreground'
                        }`}
                      >
                        {simulateSpeechDuck ? 'Speech Duck: ON' : 'Simulate Speech Duck'}
                      </button>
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
