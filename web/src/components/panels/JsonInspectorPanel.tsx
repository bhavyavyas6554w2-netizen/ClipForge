import { useMemo, useState } from 'react';
import { AlertTriangle, CheckCircle2, Copy, Download, Upload } from 'lucide-react';
import type { ClipForgeConfig } from '../../types/config';
import { serializeConfigForExport, validateConfig } from '../../utils/configSchema';
import { StudioCard } from '../ui/StudioControls';

interface JsonInspectorPanelProps {
  config: ClipForgeConfig;
  onExportJson: () => void;
  onImportText: (rawText: string) => void;
}

export function JsonInspectorPanel({
  config,
  onExportJson,
  onImportText,
}: JsonInspectorPanelProps) {
  const [copied, setCopied] = useState(false);
  const [pasteMode, setPasteMode] = useState(false);
  const [draftJson, setDraftJson] = useState('');

  const exportedObject = useMemo(() => serializeConfigForExport(config), [config]);
  const prettyJson = useMemo(() => JSON.stringify(exportedObject, null, 2), [exportedObject]);
  const issues = useMemo(() => validateConfig(config), [config]);
  const errors = issues.filter((i) => i.severity === 'error');
  const warnings = issues.filter((i) => i.severity === 'warning');

  const handleCopy = async () => {
    await navigator.clipboard.writeText(prettyJson);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="space-y-5">
      <StudioCard
        title="clipforge/config.py Schema Parity & JSON Inspector"
        description="Live output serialized identically to config.json and consumed by clipforge.config.load_config()."
        badge={errors.length === 0 ? 'Schema Valid' : `${errors.length} Errors`}
        rightSlot={
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setDraftJson(prettyJson);
                setPasteMode((p) => !p);
              }}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-border bg-muted px-3 py-1.5 text-xs font-medium text-slate-200 transition-colors hover:border-primary/50"
            >
              <Upload className="h-3.5 w-3.5" />
              {pasteMode ? 'Close Paste Editor' : 'Paste JSON'}
            </button>
            <button
              type="button"
              onClick={handleCopy}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-border bg-muted px-3 py-1.5 text-xs font-medium text-slate-200 transition-colors hover:border-primary/50"
            >
              <Copy className="h-3.5 w-3.5" />
              {copied ? 'Copied!' : 'Copy JSON'}
            </button>
            <button
              type="button"
              onClick={onExportJson}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 text-xs font-semibold text-primary-foreground transition-opacity hover:opacity-90"
            >
              <Download className="h-3.5 w-3.5" />
              Download config.json
            </button>
          </div>
        }
      >
        <div className="space-y-4">
          {/* Validation status banner */}
          {errors.length === 0 && warnings.length === 0 ? (
            <div className="flex items-center gap-2.5 rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-xs text-emerald-300">
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              <span>
                All sections verified against <code>clipforge/config.py</code> dataclasses (
                {config.channels.length} channels, 6 facecam modes, 20 font presets, 10 animations,
                schedule &amp; uploader).
              </span>
            </div>
          ) : (
            <div className="space-y-2 rounded-xl border border-amber-500/35 bg-amber-500/10 p-3.5">
              {issues.map((issue, idx) => (
                <div
                  key={`${issue.path}-${idx}`}
                  className={`flex items-center gap-2 text-xs ${
                    issue.severity === 'error' ? 'text-red-300' : 'text-amber-300'
                  }`}
                >
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                  <span className="font-mono text-[11px]">{issue.path}:</span>
                  <span>{issue.message}</span>
                </div>
              ))}
            </div>
          )}

          {pasteMode ? (
            <div className="space-y-3">
              <textarea
                aria-label="Paste config.json content"
                value={draftJson}
                onChange={(e) => setDraftJson(e.target.value)}
                rows={18}
                className="w-full rounded-xl border border-border bg-background p-4 font-mono text-xs leading-relaxed text-slate-200 outline-none focus:border-primary"
              />
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setPasteMode(false)}
                  className="cursor-pointer rounded-lg border border-border bg-muted px-3 py-1.5 text-xs text-slate-300"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={() => {
                    onImportText(draftJson);
                    setPasteMode(false);
                  }}
                  className="cursor-pointer rounded-lg bg-primary px-3.5 py-1.5 text-xs font-semibold text-primary-foreground"
                >
                  Apply Pasted JSON
                </button>
              </div>
            </div>
          ) : (
            <pre
              data-testid="json-preview-code"
              className="max-h-[520px] overflow-auto rounded-xl border border-border/80 bg-[#090b10] p-4 font-mono text-[11.5px] leading-relaxed text-slate-200"
            >
              {prettyJson}
            </pre>
          )}
        </div>
      </StudioCard>
    </div>
  );
}
