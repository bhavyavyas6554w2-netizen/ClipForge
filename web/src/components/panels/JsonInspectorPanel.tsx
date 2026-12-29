import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { AlertTriangle, CheckCircle2, Copy, Download, Upload } from 'lucide-react';
import type { ClipForgeConfig } from '../../types/config';
import { serializeConfigForExport, validateConfig } from '../../utils/configSchema';
import { PANEL_TRANSITION } from '../../utils/motion';
import { CopyConfirmIcon, ShakeContainer, TactileButton } from '../ui/MotionPrimitives';
import { PanelHeader, StudioCard } from '../ui/StudioControls';

interface JsonInspectorPanelProps {
  config: ClipForgeConfig;
  onExportJson: () => void;
  onImportText: (rawText: string) => boolean;
}

const JSON_TOKEN_REGEX =
  /("(?:\\u[a-zA-Z0-9]{4}|\\[^u]|[^\\"])*"(?:\s*:)?|\b(?:true|false|null)\b|-?\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|[{}[\],:])/g;

function renderMonochromeJsonTokens(prettyJson: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  let lastIndex = 0;
  let tokenIdx = 0;

  for (const match of prettyJson.matchAll(JSON_TOKEN_REGEX)) {
    const start = match.index ?? 0;
    if (start > lastIndex) {
      nodes.push(prettyJson.slice(lastIndex, start));
    }
    const token = match[0];
    let node: ReactNode;

    if (token.startsWith('"')) {
      if (token.endsWith(':')) {
        const keyPart = token.slice(0, -1);
        node = (
          <span key={`t-${tokenIdx++}`}>
            <span className="json-key">{keyPart}</span>
            <span className="json-punc">:</span>
          </span>
        );
      } else {
        node = (
          <span key={`t-${tokenIdx++}`} className="json-str">
            {token}
          </span>
        );
      }
    } else if (/^(?:true|false|null)$/.test(token) || /^-?\d/.test(token)) {
      node = (
        <span key={`t-${tokenIdx++}`} className="json-num">
          {token}
        </span>
      );
    } else {
      node = (
        <span key={`t-${tokenIdx++}`} className="json-punc">
          {token}
        </span>
      );
    }

    nodes.push(node);
    lastIndex = start + token.length;
  }

  if (lastIndex < prettyJson.length) {
    nodes.push(prettyJson.slice(lastIndex));
  }
  return nodes;
}

export function JsonInspectorPanel({
  config,
  onExportJson,
  onImportText,
}: JsonInspectorPanelProps) {
  const [copied, setCopied] = useState(false);
  const [downloaded, setDownloaded] = useState(false);
  const [pasteMode, setPasteMode] = useState(false);
  const [draftJson, setDraftJson] = useState('');
  const [pasteShakeSeq, setPasteShakeSeq] = useState(0);
  const copyTimerRef = useRef<number | null>(null);
  const dlTimerRef = useRef<number | null>(null);
  const prefersReduced = useReducedMotion();

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
      if (dlTimerRef.current !== null) window.clearTimeout(dlTimerRef.current);
    };
  }, []);

  const exportedPayload = useMemo(() => serializeConfigForExport(config), [config]);
  const prettyJson = useMemo(() => JSON.stringify(exportedPayload, null, 2), [exportedPayload]);
  const rootKeysCount = useMemo(
    () => Object.keys(exportedPayload as Record<string, unknown>).length,
    [exportedPayload],
  );
  const highlightedTokens = useMemo(() => renderMonochromeJsonTokens(prettyJson), [prettyJson]);

  const issues = useMemo(() => validateConfig(config), [config]);
  const errors = issues.filter((i) => i.severity === 'error');
  const warnings = issues.filter((i) => i.severity === 'warning');

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(prettyJson);
      setCopied(true);
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
      copyTimerRef.current = window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard blocked in non-HTTPS test contexts
    }
  };

  const handleDownload = () => {
    onExportJson();
    setDownloaded(true);
    if (dlTimerRef.current !== null) window.clearTimeout(dlTimerRef.current);
    dlTimerRef.current = window.setTimeout(() => setDownloaded(false), 1500);
  };

  return (
    <div className="space-y-5">
      <PanelHeader
        title="JSON"
        description="Real-time serializer matching clipforge/config.py (load_config)."
        rightSlot={
          <div className="flex flex-wrap items-center gap-2">
            <TactileButton
              type="button"
              spotlight
              onClick={() => {
                setDraftJson(prettyJson);
                setPasteMode((p) => !p);
              }}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-accent px-3.5 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
            >
              <Upload className="h-3.5 w-3.5" />
              {pasteMode ? 'Close Paste Editor' : 'Paste JSON'}
            </TactileButton>
            <TactileButton
              type="button"
              spotlight
              confirmed={copied}
              onClick={handleCopy}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-accent px-3.5 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
            >
              <CopyConfirmIcon
                confirmed={copied}
                idleIcon={<Copy className="h-3.5 w-3.5" />}
                className="h-3.5 w-3.5"
              />
              {copied ? 'Copied' : 'Copy JSON'}
            </TactileButton>
            <TactileButton
              type="button"
              spotlight
              confirmed={downloaded}
              onClick={handleDownload}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-primary px-4 py-1.5 text-xs font-semibold text-primary-foreground shadow-[0_0_18px_rgba(255,255,255,0.16)] transition-opacity hover:opacity-90"
            >
              <CopyConfirmIcon
                confirmed={downloaded}
                idleIcon={<Download className="h-3.5 w-3.5" />}
                className="h-3.5 w-3.5"
              />
              {downloaded ? 'Downloaded!' : 'Download config.json'}
            </TactileButton>
          </div>
        }
      />

      <StudioCard
        title="config.json"
        badge={errors.length === 0 ? 'Schema Valid' : `${errors.length} Errors`}
        rightSlot={
          <span className="font-mono text-[11px] tabular-nums text-muted-foreground">
            {rootKeysCount} root keys · {issues.length} notice{issues.length === 1 ? '' : 's'}
          </span>
        }
      >
        <div className="space-y-4">
          {/* Monochrome Validation Status Banner */}
          {errors.length === 0 && warnings.length === 0 ? (
            <div className="cf-recessed-surface flex items-center gap-2.5 rounded-2xl px-4 py-3 text-xs text-[var(--cf-text-secondary)]">
              <CheckCircle2 className="h-4 w-4 shrink-0 text-foreground" />
              <span>
                All sections verified against{' '}
                <code className="font-mono text-foreground">clipforge/config.py</code> dataclasses (
                {config.channels.length} channels, 6 facecam modes, 20 font presets, 10 animations,
                schedule &amp; uploader).
              </span>
            </div>
          ) : (
            <div className="cf-recessed-surface space-y-2 rounded-2xl border-[var(--cf-outline-strong)]/40 p-4">
              {issues.map((issue, idx) => (
                <div
                  key={`${issue.path}-${idx}`}
                  className="flex items-start gap-2 text-xs text-foreground"
                >
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  <span className="font-mono text-[11px] text-muted-foreground uppercase">
                    [{issue.severity}] {issue.path}:
                  </span>
                  <span>{issue.message}</span>
                </div>
              ))}
            </div>
          )}

          <AnimatePresence mode="wait" initial={false}>
          {pasteMode ? (
            <motion.div
              key="json-paste"
              initial={prefersReduced ? { opacity: 0 } : { opacity: 0, y: 6, filter: 'blur(4px)' }}
              animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
              exit={prefersReduced ? { opacity: 0 } : { opacity: 0, y: -4, filter: 'blur(3px)' }}
              transition={PANEL_TRANSITION}
            >
            <ShakeContainer shakeKey={pasteShakeSeq} className="space-y-3">
              <textarea
                aria-label="Paste config.json content"
                value={draftJson}
                onChange={(e) => setDraftJson(e.target.value)}
                rows={18}
                className="cf-scroll w-full rounded-2xl border border-border bg-accent p-4 font-mono text-xs leading-relaxed text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
              <div className="flex justify-end gap-2">
                <TactileButton
                  type="button"
                  onClick={() => setPasteMode(false)}
                  className="cursor-pointer rounded-full border border-border bg-accent px-4 py-1.5 text-xs font-medium text-[var(--cf-text-secondary)] hover:text-foreground"
                >
                  Cancel
                </TactileButton>
                <TactileButton
                  type="button"
                  spotlight
                  onClick={() => {
                    if (onImportText(draftJson)) {
                      setPasteMode(false);
                    } else {
                      setPasteShakeSeq((s) => s + 1);
                    }
                  }}
                  className="cursor-pointer rounded-full bg-primary px-4 py-1.5 text-xs font-semibold text-primary-foreground"
                >
                  Apply Pasted JSON
                </TactileButton>
              </div>
            </ShakeContainer>
            </motion.div>
          ) : (
            <motion.pre
              key="json-code"
              initial={prefersReduced ? { opacity: 0 } : { opacity: 0, y: 6, filter: 'blur(4px)' }}
              animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
              exit={prefersReduced ? { opacity: 0 } : { opacity: 0, y: -4, filter: 'blur(3px)' }}
              transition={PANEL_TRANSITION}
              data-testid="json-preview-code"
              className="cf-scroll cf-recessed-surface max-h-[540px] overflow-auto rounded-2xl p-5 font-mono text-[12px] leading-relaxed"
            >
              {highlightedTokens}
            </motion.pre>
          )}
          </AnimatePresence>
        </div>
      </StudioCard>
    </div>
  );
}
