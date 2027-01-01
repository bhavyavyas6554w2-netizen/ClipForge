import { useMemo, useState } from 'react';
import {
  AlertTriangle,
  CalendarClock,
  Check,
  Clock,
  Code2,
  Copy,
  Download,
  ExternalLink,
  Eye,
  EyeOff,
  KeyRound,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import type { ClipForgeConfig } from '../types/config';
import { serializeConfigForExport } from '../utils/configSchema';
import type { ModalOriginRect } from '../utils/motion';
import {
  OPS_WORKFLOW_SPECS,
  nyTimeToIstTime,
  nyTimeToUtcCrons,
  type SchedulableWorkflowFile,
} from '../utils/opsClient';
import { SegmentedControl } from './ui/SegmentedControl';
import { FrostedModal } from './ui/StudioControls';
import { CopyConfirmIcon, TactileButton } from './ui/MotionPrimitives';

type ExportTab = 'preset' | 'scheduler' | 'secrets';

interface ExportModalProps {
  open: boolean;
  onClose: () => void;
  originRect: ModalOriginRect | null;
  config: ClipForgeConfig;
  repoSlug?: string;
  branch?: string;
  onNotify?: (kind: 'success' | 'warning' | 'error', text: string) => void;
}

interface SecretFieldDef {
  key: string;
  label: string;
  placeholder: string;
  isSecret?: boolean;
  defaultValue?: string;
}

interface SecretGroupDef {
  id: string;
  title: string;
  description: string;
  fields: SecretFieldDef[];
}

const SECRET_GROUPS: readonly SecretGroupDef[] = [
  {
    id: 'drive_yt',
    title: 'Google Drive & YouTube OAuth',
    description: 'Paste full JSON contents into GitHub Actions Secrets, or folder IDs.',
    fields: [
      { key: 'GOOGLE_DRIVE_CREDENTIALS', label: 'Google Drive Credentials JSON', placeholder: '{"installed":...}', isSecret: true },
      { key: 'GOOGLE_TOKEN_JSON', label: 'Google Drive Token JSON', placeholder: '{"token":...}', isSecret: true },
      { key: 'YOUTUBE_CLIENT_SECRETS', label: 'YouTube Client Secrets JSON (optional)', placeholder: '{"installed":...}', isSecret: true },
      { key: 'YOUTUBE_TOKEN_JSON', label: 'YouTube Token JSON (optional)', placeholder: '{"token":...}', isSecret: true },
      { key: 'DRIVE_ACLIPS_FOLDER_ID', label: 'Drive Aclips/ Folder ID', placeholder: '1AbC...' },
      { key: 'DRIVE_CCLIPS_FOLDER_ID', label: 'Drive Cclips/ Folder ID', placeholder: '1DeF...' },
      { key: 'DRIVE_PCLIPS_FOLDER_ID', label: 'Drive Pclips/ Folder ID', placeholder: '1GhI...' },
      { key: 'DRIVE_MUSIC_FOLDER_ID', label: 'Drive Music/ Folder ID', placeholder: '1JkL...' },
      { key: 'DRIVE_STATE_FOLDER_ID', label: 'Drive _clipforge_state/ Folder ID', placeholder: '1MnO...' },
    ],
  },
  {
    id: 'ai',
    title: 'AI Providers & Whisper',
    description: 'Add any single provider or combination; ClipForge auto-fails over.',
    fields: [
      { key: 'GEMINI_API_KEY', label: 'Gemini API Key', placeholder: 'AIza...', isSecret: true },
      { key: 'OPENAI_API_KEY', label: 'OpenAI API Key', placeholder: 'sk-...', isSecret: true },
      { key: 'ANTHROPIC_API_KEY', label: 'Anthropic API Key', placeholder: 'sk-ant-...', isSecret: true },
      { key: 'DEEPSEEK_API_KEY', label: 'DeepSeek API Key', placeholder: 'sk-...', isSecret: true },
      { key: 'NVIDIA_API_KEY', label: 'NVIDIA NIM API Key', placeholder: 'nvapi-...', isSecret: true },
      { key: 'GROQ_API_KEY', label: 'Groq API Key (also Whisper Turbo)', placeholder: 'gsk_...', isSecret: true },
      { key: 'OPENROUTER_API_KEY', label: 'OpenRouter API Key', placeholder: 'sk-or-...', isSecret: true },
      { key: 'MISTRAL_API_KEY', label: 'Mistral API Key', placeholder: '...', isSecret: true },
      { key: 'XAI_API_KEY', label: 'xAI Grok API Key', placeholder: 'xai-...', isSecret: true },
      { key: 'LLM_API_KEY', label: 'Generic / Custom LLM API Key', placeholder: '...', isSecret: true },
      { key: 'AI_PROVIDER_ORDER', label: 'AI Provider Priority (Variable)', placeholder: 'deepseek,nvidia' },
      { key: 'HEALER_PROVIDER_ORDER', label: 'Healer Provider Priority (Variable)', placeholder: 'anthropic,openai' },
    ],
  },
  {
    id: 'meta',
    title: 'Meta (Instagram Reels & Facebook Reels)',
    description: 'Graph API v21.0 tokens and public MP4 base URL for Reels.',
    fields: [
      { key: 'INSTAGRAM_ACCESS_TOKEN', label: 'Instagram Access Token', placeholder: 'EAAB...', isSecret: true },
      { key: 'INSTAGRAM_IG_USER_ID', label: 'Instagram IG User ID', placeholder: '1784...' },
      { key: 'FACEBOOK_ACCESS_TOKEN', label: 'Facebook Page Access Token', placeholder: 'EAAB...', isSecret: true },
      { key: 'FACEBOOK_PAGE_ID', label: 'Facebook Page ID', placeholder: '1029...' },
      { key: 'PUBLIC_VIDEO_BASE_URL', label: 'Public Video Base URL', placeholder: 'https://cdn.example.com/clips' },
    ],
  },
  {
    id: 'alerts_vps',
    title: 'Scheduler, Alerts, Campaigns & VPS',
    description: 'Timezone variable, Gmail SMTP 7-day alerts, and optional VPS SSH secrets.',
    fields: [
      { key: 'CLIPFORGE_TIMEZONE', label: 'Pipeline Timezone', placeholder: 'America/New_York', defaultValue: 'America/New_York' },
      { key: 'GMAIL_ALERT_EMAIL', label: 'Gmail Sender Email', placeholder: 'bot@gmail.com' },
      { key: 'GMAIL_APP_PASSWORD', label: 'Gmail App Password', placeholder: 'xxxx xxxx xxxx xxxx', isSecret: true },
      { key: 'GMAIL_ALERT_TO', label: 'Gmail Alert Recipient', placeholder: 'you@gmail.com' },
      { key: 'CAMPAIGN_DISCOVERY_API_KEY', label: 'Campaign Discovery API Key', placeholder: '...', isSecret: true },
      { key: 'YT_COOKIES_TXT', label: 'Optional YouTube cookies.txt', placeholder: '# Netscape HTTP Cookie File', isSecret: true },
      { key: 'VPS_HOST', label: 'VPS Host / IP (optional)', placeholder: '203.0.113.10' },
      { key: 'VPS_USER', label: 'VPS SSH User (optional)', placeholder: 'ubuntu' },
      { key: 'VPS_PORT', label: 'VPS SSH Port (optional)', placeholder: '22' },
      { key: 'VPS_SSH_KEY', label: 'VPS Private SSH Key (optional)', placeholder: 'Paste OpenSSH private key contents', isSecret: true },
      { key: 'VPS_WORK_DIR', label: 'VPS Work Directory (optional)', placeholder: 'ClipForge' },
    ],
  },
];

const SCHEDULABLE_FILES: SchedulableWorkflowFile[] = [
  'edit-pipeline.yml',
  'upload-scheduler.yml',
  'backlog-alert.yml',
  'analytics-sync.yml',
  'sync-from-upstream.yml',
];

function formatEnvValue(raw: string): string {
  if (!raw) return '';
  if (/[\n\r\s#"'=]/.test(raw)) {
    const escaped = raw.replace(/\\/g, '\\\\').replace(/"/g, '\\"').replace(/\n/g, '\\n').replace(/\r/g, '');
    return `"${escaped}"`;
  }
  return raw;
}

export function ExportModal({
  open,
  onClose,
  originRect,
  config,
  repoSlug = '',
  branch = 'main',
  onNotify,
}: ExportModalProps) {
  const [tab, setTab] = useState<ExportTab>('preset');
  const [copiedId, setCopiedId] = useState<string | null>(null);

  // Option 2: New York (America/New_York) schedule drafts
  const [nyTimes, setNyTimes] = useState<Record<string, string>>(() => {
    const initial: Record<string, string> = {};
    for (const wf of SCHEDULABLE_FILES) {
      const spec = OPS_WORKFLOW_SPECS.find((s) => s.filename === wf);
      initial[wf] = spec?.defaultNyTime ?? '17:00';
    }
    return initial;
  });

  // Option 3: Strictly in-memory secrets (NEVER localStorage, NEVER config.json)
  const [secretValues, setSecretValues] = useState<Record<string, string>>({
    CLIPFORGE_TIMEZONE: 'America/New_York',
  });
  const [revealedKeys, setRevealedKeys] = useState<Record<string, boolean>>({});

  const cleanRepo = repoSlug.trim();
  const cleanBranch = branch.trim() || 'main';
  const hasGitHubRepo = /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(cleanRepo);

  const exportedJson = useMemo(
    () => JSON.stringify(serializeConfigForExport(config), null, 2) + '\n',
    [config],
  );

  const envFileContent = useMemo(() => {
    const lines = [
      '# ClipForge Environment Variables (Generated by Web Studio)',
      '# NEVER commit .env to version control.',
      '',
    ];
    for (const group of SECRET_GROUPS) {
      lines.push(`# ${group.title}`);
      for (const field of group.fields) {
        const val = (secretValues[field.key] ?? field.defaultValue ?? '').trim();
        if (val) {
          lines.push(`${field.key}=${formatEnvValue(val)}`);
        } else {
          lines.push(`# ${field.key}=`);
        }
      }
      lines.push('');
    }
    return lines.join('\n');
  }, [secretValues]);

  const copyText = async (id: string, text: string, successMessage: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      window.setTimeout(() => {
        setCopiedId((cur) => (cur === id ? null : cur));
      }, 1600);
      onNotify?.('success', successMessage);
    } catch {
      onNotify?.('warning', 'Clipboard access blocked; copy manually from the preview.');
    }
  };

  const downloadTextFile = (filename: string, content: string, mime = 'text/plain;charset=utf-8') => {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    onNotify?.('success', `Downloaded ${filename}.`);
  };

  return (
    <FrostedModal
      open={open}
      onClose={onClose}
      originRect={originRect}
      title="Export & Deploy Center"
      subtitle="Export full Studio preset, generate NY / IST → UTC workflow crons, or prepare .env / GitHub Secrets."
      maxWidthClass="max-w-[820px]"
    >
      <div className="space-y-4">
        {/* 3-Option Segmented Tabs */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <SegmentedControl<ExportTab>
            aria-label="Export mode"
            size="sm"
            value={tab}
            onChange={setTab}
            options={[
              {
                value: 'preset',
                label: '1. Full Preset (config.json)',
                icon: <Code2 className="h-3.5 w-3.5" />,
                testId: 'export-tab-preset',
              },
              {
                value: 'scheduler',
                label: '2. Scheduler (NY / IST → UTC)',
                icon: <CalendarClock className="h-3.5 w-3.5" />,
                testId: 'export-tab-scheduler',
              },
              {
                value: 'secrets',
                label: '3. API Keys & Secrets',
                icon: <KeyRound className="h-3.5 w-3.5" />,
                testId: 'export-tab-secrets',
              },
            ]}
          />
        </div>

        {/* OPTION 1: FULL PRESET (config.json) */}
        {tab === 'preset' && (
          <div className="space-y-4" data-testid="export-panel-preset">
            <div className="cf-recessed-surface flex flex-wrap items-center justify-between gap-3 rounded-2xl p-3.5 text-xs">
              <div className="flex flex-wrap items-center gap-2 text-muted-foreground">
                <ShieldCheck className="h-4 w-4 shrink-0 text-foreground" />
                <span>
                  Schema-validated <code className="font-mono text-foreground">config.json</code> with all{' '}
                  <strong className="text-foreground">{config.channels.length} channels</strong>, facecam, subtitles, music, branding, campaigns, storage, and{' '}
                  <strong className="text-foreground">{config.schedule.timezone}</strong> schedule.
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <TactileButton
                  type="button"
                  data-testid="export-copy-json-btn"
                  spotlight
                  confirmed={copiedId === 'full-json'}
                  onClick={() =>
                    void copyText('full-json', exportedJson, 'Copied full config.json to clipboard.')
                  }
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-accent px-3.5 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
                >
                  <CopyConfirmIcon
                    confirmed={copiedId === 'full-json'}
                    idleIcon={<Copy className="h-3.5 w-3.5" />}
                    className="h-3.5 w-3.5"
                  />
                  <span>{copiedId === 'full-json' ? 'Copied JSON' : 'Copy Full JSON'}</span>
                </TactileButton>

                <TactileButton
                  type="button"
                  data-testid="export-download-json-btn"
                  spotlight
                  onClick={() =>
                    downloadTextFile('config.json', exportedJson, 'application/json;charset=utf-8')
                  }
                  style={{ boxShadow: 'var(--cf-active-glow)' }}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-primary px-4 py-1.5 text-xs font-semibold text-primary-foreground hover:opacity-90"
                >
                  <Download className="h-3.5 w-3.5" />
                  <span>Download config.json</span>
                </TactileButton>

                {hasGitHubRepo && (
                  <a
                    href={`https://github.com/${cleanRepo}/edit/${encodeURIComponent(cleanBranch)}/config.json`}
                    target="_blank"
                    rel="noopener noreferrer"
                    data-testid="export-github-config-link"
                    className="inline-flex items-center gap-1.5 rounded-full border border-border bg-accent px-3.5 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
                  >
                    <span>Edit config.json on GitHub</span>
                    <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                )}
              </div>
            </div>

            <pre className="cf-recessed-surface cf-scroll max-h-72 overflow-auto rounded-2xl p-4 font-mono text-[11px] leading-relaxed text-[var(--cf-text-secondary)]">
              {exportedJson}
            </pre>
          </div>
        )}

        {/* OPTION 2: SCHEDULER (NY / IST -> UTC WORKFLOWS) */}
        {tab === 'scheduler' && (
          <div className="space-y-3" data-testid="export-panel-scheduler">
            <div className="cf-recessed-surface flex items-center gap-2 rounded-2xl p-3 text-xs text-muted-foreground">
              <Clock className="h-4 w-4 shrink-0 text-foreground" />
              <span>
                Set daily times in <strong className="text-foreground">New York (EST, UTC-5)</strong>. Preview shows the <strong className="text-foreground">IST</strong> equivalent and exact <code className="font-mono text-foreground">on.schedule</code> YAML block for each workflow.
              </span>
            </div>

            <div className="cf-scroll max-h-[55vh] space-y-3 overflow-y-auto pr-1">
              {SCHEDULABLE_FILES.map((wfFile) => {
                const spec = OPS_WORKFLOW_SPECS.find((s) => s.filename === wfFile)!;
                const nyVal = nyTimes[wfFile] ?? spec.defaultNyTime ?? '17:00';
                const conv = nyTimeToUtcCrons(
                  nyVal,
                  spec.cadenceSlots
                    ? {
                        multiSlotCount: spec.cadenceSlots,
                        slotGapMinutes: spec.cadenceGapMinutes ?? 10,
                      }
                    : undefined,
                );
                const istSingle = nyTimeToIstTime(nyVal);
                const yamlSnippet = conv.valid
                  ? [
                      'on:',
                      '  schedule:',
                      ...conv.crons.map((c) => `    - cron: "${c}"`),
                    ].join('\n')
                  : '# Enter a valid HH:MM New York time';

                return (
                  <div
                    key={wfFile}
                    className="cf-recessed-surface space-y-2.5 rounded-2xl p-3.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-xs font-semibold text-foreground">{spec.title}</span>
                          <span className="font-mono text-[10.5px] text-muted-foreground">
                            {wfFile}
                          </span>
                        </div>
                        <p className="text-[11px] text-muted-foreground">
                          {conv.valid ? (
                            <>
                              NY:{' '}
                              <span className="font-mono text-foreground">
                                {conv.nySlots.length > 1
                                  ? `${conv.nySlots[0]}–${conv.nySlots[conv.nySlots.length - 1]} EST`
                                  : `${conv.nyTime} EST`}
                              </span>{' '}
                              · IST:{' '}
                              <span className="font-mono text-foreground">
                                {conv.istSlots.length > 1
                                  ? `${conv.istSlots[0]}–${conv.istSlots[conv.istSlots.length - 1]} IST`
                                  : `${istSingle} IST`}
                              </span>{' '}
                              · UTC cron:{' '}
                              <code className="rounded bg-accent px-1.5 py-0.5 font-mono text-foreground">
                                {conv.crons.join(' | ')}
                              </code>
                            </>
                          ) : (
                            conv.error
                          )}
                        </p>
                      </div>

                      <div className="flex flex-wrap items-center gap-2">
                        <input
                          type="time"
                          aria-label={`${spec.title} New York time`}
                          value={nyVal}
                          onChange={(e) =>
                            setNyTimes((prev) => ({ ...prev, [wfFile]: e.target.value }))
                          }
                          className="rounded-full border border-border bg-accent px-3 py-1 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                        />

                        <TactileButton
                          type="button"
                          spotlight
                          disabled={!conv.valid}
                          confirmed={copiedId === `yaml-${wfFile}`}
                          onClick={() =>
                            void copyText(
                              `yaml-${wfFile}`,
                              yamlSnippet,
                              `Copied ${wfFile} schedule YAML block.`,
                            )
                          }
                          className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-border bg-accent px-3 py-1 text-[11px] font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)] disabled:opacity-50"
                        >
                          {copiedId === `yaml-${wfFile}` ? (
                            <Check className="h-3 w-3" />
                          ) : (
                            <Copy className="h-3 w-3" />
                          )}
                          <span>{copiedId === `yaml-${wfFile}` ? 'Copied' : 'Copy YAML'}</span>
                        </TactileButton>

                        {hasGitHubRepo && (
                          <a
                            href={`https://github.com/${cleanRepo}/edit/${encodeURIComponent(cleanBranch)}/.github/workflows/${wfFile}`}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 rounded-full border border-border bg-accent px-3 py-1 text-[11px] font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
                          >
                            <span>GitHub</span>
                            <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                      </div>
                    </div>

                    <pre className="rounded-xl border border-border/60 bg-background/60 px-3 py-2 font-mono text-[10.5px] leading-relaxed text-[var(--cf-text-secondary)]">
                      {yamlSnippet}
                    </pre>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* OPTION 3: API KEYS & SECRETS (.env / GITHUB SECRETS) */}
        {tab === 'secrets' && (
          <div className="space-y-4" data-testid="export-panel-secrets">
            <div className="cf-recessed-surface flex flex-wrap items-start justify-between gap-3 rounded-2xl border-[var(--cf-outline-strong)]/50 p-3.5 text-xs">
              <div className="flex items-start gap-2.5">
                <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-foreground" />
                <div className="space-y-1 text-[var(--cf-text-secondary)]">
                  <p className="font-semibold text-foreground">
                    Never commit API keys via GitHub&apos;s pencil file editor.
                  </p>
                  <p className="text-[11px] leading-relaxed">
                    Values typed here stay strictly in browser RAM (never saved to{' '}
                    <code className="font-mono text-foreground">localStorage</code> or{' '}
                    <code className="font-mono text-foreground">config.json</code>). Paste them only into{' '}
                    <strong className="text-foreground">Settings → Secrets and variables → Actions</strong> or your local{' '}
                    <code className="font-mono text-foreground">.env</code> file.
                  </p>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <TactileButton
                  type="button"
                  data-testid="export-copy-env-btn"
                  spotlight
                  confirmed={copiedId === 'env-block'}
                  onClick={() =>
                    void copyText('env-block', envFileContent, 'Copied .env block to clipboard.')
                  }
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-accent px-3.5 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
                >
                  <CopyConfirmIcon
                    confirmed={copiedId === 'env-block'}
                    idleIcon={<Copy className="h-3.5 w-3.5" />}
                    className="h-3.5 w-3.5"
                  />
                  <span>{copiedId === 'env-block' ? 'Copied .env' : 'Copy .env Block'}</span>
                </TactileButton>

                <TactileButton
                  type="button"
                  data-testid="export-download-env-btn"
                  spotlight
                  onClick={() => downloadTextFile('.env', envFileContent)}
                  style={{ boxShadow: 'var(--cf-active-glow)' }}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-primary px-4 py-1.5 text-xs font-semibold text-primary-foreground hover:opacity-90"
                >
                  <Download className="h-3.5 w-3.5" />
                  <span>Download .env</span>
                </TactileButton>

                {hasGitHubRepo && (
                  <a
                    href={`https://github.com/${cleanRepo}/settings/secrets/actions`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 rounded-full border border-border bg-accent px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
                  >
                    <span>GitHub Secrets</span>
                    <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                )}
              </div>
            </div>

            <div className="cf-scroll max-h-[48vh] space-y-4 overflow-y-auto pr-1">
              {SECRET_GROUPS.map((group) => (
                <div key={group.id} className="cf-recessed-surface space-y-3 rounded-2xl p-4">
                  <div>
                    <h3 className="text-xs font-semibold text-foreground">{group.title}</h3>
                    <p className="text-[11px] text-muted-foreground">{group.description}</p>
                  </div>

                  <div className="space-y-2.5">
                    {group.fields.map((field) => {
                      const val = secretValues[field.key] ?? field.defaultValue ?? '';
                      const isMasked = Boolean(field.isSecret) && !revealedKeys[field.key];
                      return (
                        <div
                          key={field.key}
                          className="grid grid-cols-1 items-center gap-2 sm:grid-cols-[220px_minmax(0,1fr)_auto]"
                        >
                          <div className="min-w-0">
                            <div className="truncate font-mono text-[11px] font-semibold text-foreground">
                              {field.key}
                            </div>
                            <div className="truncate text-[10.5px] text-muted-foreground">
                              {field.label}
                            </div>
                          </div>

                          <div className="relative">
                            <input
                              type={isMasked ? 'password' : 'text'}
                              autoComplete="off"
                              spellCheck={false}
                              value={val}
                              onChange={(e) =>
                                setSecretValues((prev) => ({
                                  ...prev,
                                  [field.key]: e.target.value,
                                }))
                              }
                              placeholder={field.placeholder}
                              aria-label={field.key}
                              className="w-full rounded-full border border-border bg-accent py-1.5 pr-9 pl-3.5 font-mono text-[11px] text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                            />
                            {field.isSecret && (
                              <button
                                type="button"
                                onClick={() =>
                                  setRevealedKeys((prev) => ({
                                    ...prev,
                                    [field.key]: !prev[field.key],
                                  }))
                                }
                                aria-label={isMasked ? `Show ${field.key}` : `Hide ${field.key}`}
                                className="absolute top-1/2 right-2.5 inline-flex h-6 w-6 -translate-y-1/2 cursor-pointer items-center justify-center rounded-full text-muted-foreground hover:text-foreground"
                              >
                                {isMasked ? (
                                  <Eye className="h-3.5 w-3.5" />
                                ) : (
                                  <EyeOff className="h-3.5 w-3.5" />
                                )}
                              </button>
                            )}
                          </div>

                          <div className="flex items-center gap-1.5">
                            <button
                              type="button"
                              onClick={() =>
                                void copyText(
                                  `name-${field.key}`,
                                  field.key,
                                  `Copied secret name ${field.key}.`,
                                )
                              }
                              className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-border bg-accent px-2.5 py-1 text-[10.5px] font-medium text-foreground hover:border-[var(--cf-outline-strong)]"
                            >
                              {copiedId === `name-${field.key}` ? (
                                <Check className="h-3 w-3" />
                              ) : (
                                <Copy className="h-3 w-3" />
                              )}
                              <span>Name</span>
                            </button>
                            <button
                              type="button"
                              disabled={!val}
                              onClick={() =>
                                void copyText(
                                  `val-${field.key}`,
                                  val,
                                  `Copied value for ${field.key}.`,
                                )
                              }
                              className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-border bg-accent px-2.5 py-1 text-[10.5px] font-medium text-foreground hover:border-[var(--cf-outline-strong)] disabled:cursor-not-allowed disabled:opacity-45"
                            >
                              {copiedId === `val-${field.key}` ? (
                                <Check className="h-3 w-3" />
                              ) : (
                                <Copy className="h-3 w-3" />
                              )}
                              <span>Value</span>
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>

            <p className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
              <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
              <span>Closing or refreshing this tab clears all entered secrets from memory automatically.</span>
            </p>
          </div>
        )}
      </div>
    </FrostedModal>
  );
}
