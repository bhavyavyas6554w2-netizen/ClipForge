import assert from 'node:assert/strict';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const WEB_ROOT = path.resolve(__dirname, '..');

let viteServer;
let configSchema;
let analyticsSnapshot;
let manualClip;
let opsClient;
let opsProxyShared;
let presetsModule;

test.before(async () => {
  viteServer = await createServer({
    root: WEB_ROOT,
    logLevel: 'silent',
    server: { middlewareMode: true },
    appType: 'custom',
    optimizeDeps: { noDiscovery: true },
  });
  configSchema = await viteServer.ssrLoadModule('/src/utils/configSchema.ts');
  analyticsSnapshot = await viteServer.ssrLoadModule('/src/utils/analyticsSnapshot.ts');
  manualClip = await viteServer.ssrLoadModule('/src/utils/manualClip.ts');
  opsClient = await viteServer.ssrLoadModule('/src/utils/opsClient.ts');
  opsProxyShared = await viteServer.ssrLoadModule('/functions/api/ops/_shared.ts');
  presetsModule = await viteServer.ssrLoadModule('/src/data/presets.ts');
});

test.after(async () => {
  if (viteServer) {
    await viteServer.close();
  }
});

test('configSchema clamps extreme, negative, NaN, Infinity, and null fields on import and export', () => {
  const hostileConfig = {
    brand_name: 'Chaos Studio',
    channels: null,
    scanner: { lookback_hours: -9999, max_rss_entries: 999999, request_timeout_seconds: NaN },
    moments: {
      min_clip_seconds: 500,
      max_clip_seconds: 10, // inverted!
      target_clip_seconds: -100,
      min_gap_seconds: -9999,
      energy_threshold_z: Infinity,
      min_score_threshold: -50,
      whisper_cpu_threads: 9999,
    },
    drive: { top_k: 999999 },
    storage: { soft_timeout_minutes: -999, lite_matrix_workers: 500 },
    editor: {
      target_width: -9999,
      target_height: 999999,
      fps: 999,
      video_crf: -50,
      facecam: {
        radius: 9999,
        size_ratio: 99,
        split_ratio: -2,
        x_offset: 999999,
        y_offset: -9999,
        sample_frames: 9999,
        min_detection_confidence: Infinity,
      },
      subtitles: {
        size: 999999,
        x_percent: 9999,
        y_percent: -500,
        max_words_per_line: 9999,
        custom_blocked_words: ['ok', '  [(*?\\  ', 'ok', ''],
      },
      branding: {
        logo_size: 9999,
        logo_data_url: 'data:image/svg+xml;base64,PHN2Zz48L3N2Zz4=',
        end_card_seconds: 9999,
      },
    },
    schedule: {
      upload_interval_minutes: 99999,
      daily_upload_cap: 99999,
      backlog_alert_days: -50,
      platforms: null,
    },
    direct_upload: {
      max_uploads_per_run: 9999,
    },
  };

  const { config, warnings } = configSchema.normalizeImportedConfig(hostileConfig);
  assert.ok(warnings.length >= 1); // blocked SVG data URL warning
  assert.equal(config.editor.branding.logo_data_url, '');

  // Check clamping invariants
  assert.ok(config.moments.min_clip_seconds >= 1 && config.moments.min_clip_seconds <= 600);
  assert.ok(config.moments.max_clip_seconds >= config.moments.min_clip_seconds);
  assert.ok(config.moments.min_gap_seconds >= 0 && config.moments.min_gap_seconds <= 600);
  assert.equal(config.editor.target_width, 64);
  assert.equal(config.editor.target_height, 3840);
  assert.equal(config.editor.fps, 60);
  assert.equal(config.editor.video_crf, 14);
  assert.equal(config.editor.facecam.x_offset, 3840);
  assert.equal(config.editor.facecam.y_offset, 0);
  assert.equal(config.editor.subtitles.size, 140);
  assert.equal(config.editor.subtitles.max_words_per_line, 10);
  assert.equal(config.editor.branding.logo_size, 96);
  assert.equal(config.editor.branding.end_card_seconds, 10);
  assert.equal(config.schedule.daily_upload_cap, 50);

  // Poison live React state with NaN/Infinity directly and verify serializeConfigForExport clamps
  config.editor.subtitles.size = NaN;
  config.editor.facecam.radius = Infinity;
  config.moments.min_clip_seconds = 100;
  config.moments.max_clip_seconds = 15;
  const exported = configSchema.serializeConfigForExport(config);
  assert.equal(Number.isFinite(exported.editor.subtitles.size), true);
  assert.equal(Number.isFinite(exported.editor.facecam.radius), true);
  assert.ok(exported.moments.max_clip_seconds >= exported.moments.min_clip_seconds);
});

test('analyticsSnapshot rejects demo/garbage and deeply sanitizes missing nested keys, null arrays, NaN, and Infinity', () => {
  for (const garbage of [null, [], 'str', 123, {}]) {
    assert.throws(() => analyticsSnapshot.validateAndParseAnalyticsSnapshot(garbage));
  }
  assert.throws(() =>
    analyticsSnapshot.validateAndParseAnalyticsSnapshot({
      mode: 'demo_preview',
      total: { kpis: {}, daily_series: [] },
      youtube: {},
      instagram: {},
      facebook: {},
    }),
  );

  // Hostile snapshot with missing nested objects, null arrays, NaN, -9999, and Infinity
  const parsed = analyticsSnapshot.validateAndParseAnalyticsSnapshot({
    mode: 'partial',
    date_range: '28d',
    days: Infinity,
    notes: null,
    custom_platforms: null,
    total: {
      kpis: {
        views: { value: -9999, previous: NaN, delta_pct: Infinity },
        watch_time_hours: { value: NaN },
      },
      daily_series: [{ date: '2026-12-01', total_views: NaN, total_watch_hours: Infinity }],
      top_clips: null,
      source_channels: null,
      platform_share: null,
    },
    youtube: {
      kpis: null,
      daily_series: null,
      realtime: null,
      audience: { active_hours_heatmap: null },
    },
    instagram: { kpis: {}, audience: { active_hours_by_day: null } },
    facebook: { monetization: null },
  });

  assert.equal(parsed.data_mode, 'partial');
  assert.equal(parsed.total.kpis.views.value, 0);
  assert.equal(parsed.total.kpis.views.previous, 0);
  assert.equal(parsed.total.kpis.views.delta_pct, 0);
  assert.equal(parsed.total.kpis.interactions.value, 0);
  assert.equal(parsed.total.daily_series[0].total_views, 0);
  assert.deepEqual(parsed.total.top_clips, []);
  assert.deepEqual(parsed.youtube.realtime.hourly_48h, []);
  assert.deepEqual(parsed.youtube.audience.active_hours_heatmap, []);
  assert.equal(parsed.facebook.monetization.eligibility.followers_target, 10000);
});

test('manualClip URL and GitHub connection validators block hostile inputs cleanly', () => {
  // Invalid URLs, playlists, internal whitespace, injection, private IPs
  for (const badUrl of [
    'not a url',
    '   ',
    'https://www.youtube.com/playlist?list=PLxyz123',
    'https://www.youtube.com/watch?v=dQw4w9WgXcQ; rm -rf /',
    'https://www.youtube.com/watch?v=dQw4\nw9WgXcQ',
    'https://example.com/video file.mp4',
    'http://127.0.0.1:8080/video.mp4',
    '-flag-injection',
    `https://example.com/${'a'.repeat(2100)}`,
  ]) {
    const res = manualClip.validateManualVideoUrl(badUrl);
    assert.equal(res.valid, false, `Expected invalid URL: ${badUrl}`);
  }

  // Valid youtu.be and Shorts URLs work
  const shortRes = manualClip.validateManualVideoUrl('https://youtube.com/shorts/dQw4w9WgXcQ?feature=share');
  assert.equal(shortRes.valid, true);
  assert.equal(shortRes.videoId, 'dQw4w9WgXcQ');

  const youtuBeRes = manualClip.validateManualVideoUrl('  https://youtu.be/dQw4w9WgXcQ?t=12  ');
  assert.equal(youtuBeRes.valid, true);
  assert.equal(youtuBeRes.videoId, 'dQw4w9WgXcQ');

  // GitHub PAT/repo validation
  assert.notEqual(manualClip.validateGitHubConnection({ repo: 'bad repo', branch: 'main', token: 'pat' }), null);
  assert.notEqual(manualClip.validateGitHubConnection({ repo: 'a/b', branch: '../etc', token: 'pat' }), null);
  assert.notEqual(manualClip.validateGitHubConnection({ repo: 'a/b', branch: 'main', token: 'pat with space' }), null);
  assert.notEqual(manualClip.validateGitHubConnection({ repo: 'a/b', branch: 'main', token: 'x'.repeat(350) }), null);
  assert.equal(manualClip.validateGitHubConnection({ repo: 'owner/repo', branch: 'main', token: 'github_pat_123456' }), null);
});

test('Pass 1B hardening: prototype guard, secret stripping on export, URL host check, logo magic bytes, and submission validation', () => {
  // 1. Prototype keys like "constructor" and "toString" must not pollute alias lookups
  assert.equal(configSchema.normalizeFacecamLayout('constructor'), 'round');
  assert.equal(configSchema.normalizeSubtitleAnimation('toString'), 'karaoke_color_fill');
  assert.equal(configSchema.normalizeSubtitleFilter('valueOf'), 'thick_outer_stroke');

  // 2. Incomplete URL substring check replaced by strict hostname parsing
  assert.equal(
    configSchema.normalizeCampaignMarketplace(
      'custom',
      'https://evil.example/https://whop.com/offer',
    ),
    'other',
  );
  assert.equal(
    configSchema.normalizeCampaignMarketplace('', 'https://dash.whop.com/campaigns'),
    'whop',
  );

  // 3. Invalid PNG/JPEG/WebP base64 magic bytes rejected; valid PNG magic header accepted
  const badLogoRes = configSchema.normalizeLogoDataUrl('data:image/png;base64,AAAA');
  assert.equal(badLogoRes.value, '');
  assert.ok(badLogoRes.warning);

  // 1x1 valid PNG magic bytes base64 prefix (89 50 4E 47 0D 0A 1A 0A)
  const validPng =
    'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==';
  assert.equal(configSchema.normalizeLogoDataUrl(validPng).value, validPng);

  // 4. serializeConfigForExport strips recognized raw tokens instead of exporting them
  const rawSecret = 'sk-' + 'live-leaked-secret-value-999';
  const imported = configSchema.normalizeImportedConfig({
    custom_platforms: [
      {
        id: 'plat1',
        name: 'Plat 1',
        enabled: true,
        upload: { enabled: true, endpoint_url: 'https://api.example.com/u', api_key_env_var: rawSecret },
        analytics: { enabled: true, endpoint_url: 'https://api.example.com/a', api_key_env_var: rawSecret },
      },
    ],
    campaigns: {
      enabled: true,
      discovery_api_key_env_var: rawSecret,
    },
  });
  const exported = configSchema.serializeConfigForExport(imported.config);
  assert.equal(exported.custom_platforms[0].upload.api_key_env_var, '');
  assert.equal(exported.custom_platforms[0].analytics.api_key_env_var, '');
  assert.equal(exported.campaigns.discovery_api_key_env_var, 'CAMPAIGN_DISCOVERY_API_KEY');

  // 5. Malformed submission imports ([null], [{}], duplicate IDs) are rejected
  assert.throws(() => configSchema.parseSubmissionsPayload([null]));
  assert.throws(() => configSchema.parseSubmissionsPayload([{}]));
  assert.throws(() =>
    configSchema.parseSubmissionsPayload([
      { submission_id: 's1', clip_id: 'c1', published_url: 'https://youtu.be/a' },
      { submission_id: 's1', clip_id: 'c2', published_url: 'https://youtu.be/b' },
    ]),
  );

  // 6. analyticsSnapshot preserves nullable string fields & rejects non-array active_hours_by_day values
  const snap = analyticsSnapshot.validateAndParseAnalyticsSnapshot({
    mode: 'live',
    date_range: '7d',
    scheduler_state: { found: true, total_logged_uploads: 2, last_upload_date: '2026-12-28', platforms_active: ['youtube'] },
    connected_sources: { youtube: { connected: true, status: 'live', account_name: 'CreatorYT' } },
    total: { kpis: {}, daily_series: [null, { date: '2026-12-28', total_views: 120 }] },
    youtube: {},
    instagram: { audience: { active_hours_by_day: { Fri: 1, Sat: [10, 20] } } },
    facebook: {},
  });
  assert.equal(snap.scheduler_state.last_upload_date, '2026-12-28');
  assert.equal(snap.connected_sources.youtube.account_name, 'CreatorYT');
  assert.equal(snap.total.daily_series.length, 1);
  assert.equal('Fri' in snap.instagram.audience.active_hours_by_day, false);
  assert.deepEqual(snap.instagram.audience.active_hours_by_day.Sat, [10, 20]);
});

test('Creator name tag schema defaults, bounds, prototype guard, and layout coordinates', () => {
  // Backward compatibility when creator_tag_* fields are omitted
  const legacy = configSchema.normalizeImportedConfig({
    editor: {
      facecam: {
        enabled: true,
        layout: 'round',
        position: 'top_right',
      },
    },
  });
  assert.equal(legacy.config.editor.facecam.creator_tag_enabled, true);
  assert.equal(legacy.config.editor.facecam.creator_tag_position, 'below_cam');
  assert.equal(legacy.config.editor.facecam.creator_tag_x, 0.5);
  assert.equal(legacy.config.editor.facecam.creator_tag_y, 0.36);
  assert.equal(legacy.config.editor.facecam.creator_tag_bg_opacity, 0.7);
  assert.equal(legacy.config.editor.branding.watermark_bg_opacity, 0.78);

  // Strip @ and trailing generic channel suffixes
  assert.equal(configSchema.stripCreatorNameSuffixes('@IShowSpeed'), 'IShowSpeed');
  assert.equal(configSchema.stripCreatorNameSuffixes('MrBeast Gaming'), 'MrBeast');
  assert.equal(configSchema.stripCreatorNameSuffixes('@MrBeastGaming'), 'MrBeast');
  assert.equal(configSchema.stripCreatorNameSuffixes('KaiCenat Live HD'), 'KaiCenat');
  assert.equal(configSchema.stripCreatorNameSuffixes('Valkyrae Official TV'), 'Valkyrae');
  assert.equal(configSchema.stripCreatorNameSuffixes('Gaming'), 'Gaming');

  // Prototype pollution and extreme / NaN values are clamped safely
  assert.equal(configSchema.normalizeCreatorTagPosition('constructor'), 'below_cam');
  const chaos = configSchema.normalizeImportedConfig({
    editor: {
      facecam: {
        creator_tag_enabled: false,
        creator_tag_position: 'custom',
        creator_tag_x: 1.9,
        creator_tag_y: Number.NaN,
        creator_tag_bg_opacity: -0.5,
      },
      branding: {
        watermark_bg_opacity: 2.5,
      },
    },
  });
  assert.equal(chaos.config.editor.facecam.creator_tag_enabled, false);
  assert.equal(chaos.config.editor.facecam.creator_tag_position, 'custom');
  assert.equal(chaos.config.editor.facecam.creator_tag_x, 1);
  assert.equal(chaos.config.editor.facecam.creator_tag_y, 0.36);
  assert.equal(chaos.config.editor.facecam.creator_tag_bg_opacity, 0);
  assert.equal(chaos.config.editor.branding.watermark_bg_opacity, 1);

  const exported = configSchema.serializeConfigForExport(chaos.config);
  assert.equal(exported.editor.facecam.creator_tag_enabled, false);
  assert.equal(exported.editor.facecam.creator_tag_position, 'custom');
  assert.equal(exported.editor.facecam.creator_tag_x, 1);
  assert.equal(exported.editor.facecam.creator_tag_bg_opacity, 0);
  assert.equal(exported.editor.branding.watermark_bg_opacity, 1);

  // Coordinate parity across PiP and split layouts
  const pipXY = configSchema.resolveCreatorTagNormXY({
    ...legacy.config.editor,
    facecam: { ...legacy.config.editor.facecam, layout: 'round', position: 'top_right' },
  });
  assert.ok(pipXY.x > 0.7 && pipXY.y > 0.15 && pipXY.y < 0.3);

  const topHalfXY = configSchema.resolveCreatorTagNormXY({
    ...legacy.config.editor,
    facecam: { ...legacy.config.editor.facecam, layout: 'top_half', split_ratio: 0.5 },
  });
  assert.equal(topHalfXY.x, 0.5);
  assert.ok(topHalfXY.y < 0.5);

  const rightSplitXY = configSchema.resolveCreatorTagNormXY({
    ...legacy.config.editor,
    facecam: { ...legacy.config.editor.facecam, layout: 'right_split', split_ratio: 0.5 },
  });
  assert.ok(rightSplitXY.x > 0.5);
});

test('IST <-> UTC cron conversion handles daily triggers, 6-slot cadences, midnight wrap, and validation', () => {
  const editConv = opsClient.istTimeToUtcCrons('05:00');
  assert.equal(editConv.valid, true);
  assert.deepEqual(editConv.crons, ['30 23 * * *']);
  assert.deepEqual(editConv.utcSlots, ['23:30']);

  const backEdit = opsClient.utcCronsToIstSchedule(['30 23 * * *']);
  assert.equal(backEdit.istTime, '05:00');
  assert.equal(backEdit.isCustomCron, false);

  // 07:00 IST -> 01:30..02:20 UTC splits cleanly into 2 cron lines
  const upload7am = opsClient.istTimeToUtcCrons('07:00', { multiSlotCount: 6, slotGapMinutes: 10 });
  assert.equal(upload7am.valid, true);
  assert.deepEqual(upload7am.crons, ['30,40,50 1 * * *', '0,10,20 2 * * *']);
  assert.deepEqual(upload7am.istSlots, ['07:00', '07:10', '07:20', '07:30', '07:40', '07:50']);

  const backUpload = opsClient.utcCronsToIstSchedule(upload7am.crons);
  assert.equal(backUpload.istTime, '07:00');
  assert.deepEqual(backUpload.istSlots, ['07:00', '07:10', '07:20', '07:30', '07:40', '07:50']);

  // 07:30 IST -> 02:00 UTC fits in 1 cron line
  const upload730am = opsClient.istTimeToUtcCrons('07:30', { multiSlotCount: 6, slotGapMinutes: 10 });
  assert.deepEqual(upload730am.crons, ['0,10,20,30,40,50 2 * * *']);

  assert.equal(opsClient.istTimeToUtcCrons('25:99').valid, false);
});

test('YAML cron updater replaces only on.schedule cron lines cleanly (1->2 and 2->1) without mutating jobs', () => {
  const sampleYaml = [
    'name: ClipForge Upload Scheduler (7 AM, 10-Min Cadence)',
    '',
    'on:',
    '  schedule:',
    '    # Runs at 07:00..07:50',
    '    - cron: "0,10,20,30,40,50 7 * * *"',
    '  workflow_dispatch:',
    '    inputs:',
    '      mode:',
    '        default: "slot"',
    '',
    'jobs:',
    '  upload-on-github:',
    '    runs-on: ubuntu-latest',
    '',
  ].join('\n');

  const splitRes = opsClient.updateScheduleCronInWorkflowYaml(sampleYaml, [
    '30,40,50 1 * * *',
    '0,10,20 2 * * *',
  ]);
  assert.deepEqual(splitRes.appliedCrons, ['30,40,50 1 * * *', '0,10,20 2 * * *']);
  assert.ok(splitRes.updatedYaml.includes('    - cron: "30,40,50 1 * * *"\n    - cron: "0,10,20 2 * * *"'));
  assert.ok(splitRes.updatedYaml.includes('  workflow_dispatch:'));
  assert.ok(splitRes.updatedYaml.includes('    # Runs at 07:00..07:50'));

  // Round-trip back from 2 cron lines -> 1 cron line
  const mergedRes = opsProxyShared.updateWorkflowScheduleCronInYaml(splitRes.updatedYaml, [
    '0,10,20,30,40,50 2 * * *',
  ]);
  assert.deepEqual(
    opsProxyShared.extractScheduleCronsFromYaml(mergedRes.updatedYaml),
    ['0,10,20,30,40,50 2 * * *'],
  );

  // Reject hostile cron injection
  assert.throws(() =>
    opsProxyShared.updateWorkflowScheduleCronInYaml(sampleYaml, ['0 5 * * *; rm -rf /']),
  );
});

test('Cloudflare Ops Proxy enforces repo/workflow allowlists, same-origin CSRF, and token redaction', () => {
  assert.equal(opsProxyShared.resolveProxyConfig({}), null);
  assert.equal(
    opsProxyShared.resolveProxyConfig({
      CF_GITHUB_TOKEN: 'tok_value_12345',
      CF_GITHUB_OWNER: '../evil',
      CF_GITHUB_REPO: 'ClipForge',
    }),
    null,
  );
  const validCfg = opsProxyShared.resolveProxyConfig({
    CF_GITHUB_TOKEN: 'tok_value_12345',
    CF_GITHUB_OWNER: 'owner',
    CF_GITHUB_REPO: 'ClipForge',
    CF_GITHUB_BRANCH: 'main',
  });
  assert.equal(validCfg?.repoSlug, 'owner/ClipForge');

  assert.equal(opsProxyShared.ALLOWED_WORKFLOWS.has('edit-pipeline.yml'), true);
  assert.equal(opsProxyShared.ALLOWED_WORKFLOWS.has('ci.yml'), false);
  assert.equal(opsProxyShared.SCHEDULABLE_WORKFLOWS.has('manual-clip.yml'), false);

  const crossOriginReq = new Request('https://studio.example.com/api/ops/dispatch', {
    method: 'POST',
    headers: { Origin: 'https://evil.example.com' },
  });
  assert.equal(opsProxyShared.requireSameOrigin(crossOriginReq)?.status, 403);

  const sameOriginReq = new Request('https://studio.example.com/api/ops/dispatch', {
    method: 'POST',
    headers: { Origin: 'https://studio.example.com' },
  });
  assert.equal(opsProxyShared.requireSameOrigin(sameOriginReq), null);

  const fakePat = 'github_' + 'pat_1234567890abcdefghij';
  const redacted = opsProxyShared.redactPotentialSecrets(`Bearer ${fakePat} failed`, fakePat);
  assert.equal(redacted.includes(fakePat), false);
});

test('NY (America/New_York EST) <-> UTC cron conversions and Full Preset export parity', () => {
  // 5:00 PM EST -> 22:00 UTC
  const editNy = opsClient.nyTimeToUtcCrons('17:00');
  assert.equal(editNy.valid, true);
  assert.deepEqual(editNy.crons, ['0 22 * * *']);
  assert.equal(opsClient.nyTimeToIstTime('17:00'), '03:30');

  // 7:00 AM EST (6x10m) -> 0,10,20,30,40,50 12 * * *
  const uploadNy = opsClient.nyTimeToUtcCrons('07:00', { multiSlotCount: 6, slotGapMinutes: 10 });
  assert.deepEqual(uploadNy.crons, ['0,10,20,30,40,50 12 * * *']);
  assert.equal(opsClient.utcCronsToNySchedule(uploadNy.crons).nyTime, '07:00');

  // 8:00 PM EST -> 01:00 UTC, 9:00 PM EST -> 02:00 UTC, 12:00 AM EST -> 05:00 UTC
  assert.deepEqual(opsClient.nyTimeToUtcCrons('20:00').crons, ['0 1 * * *']);
  assert.deepEqual(opsClient.nyTimeToUtcCrons('21:00').crons, ['0 2 * * *']);
  assert.deepEqual(opsClient.nyTimeToUtcCrons('00:00').crons, ['0 5 * * *']);

  // Full Preset export preserves all Studio sections and NY defaults
  const def = presetsModule.createDefaultConfig();
  const exported = configSchema.serializeConfigForExport(def);
  for (const key of [
    'brand_name',
    'channels',
    'scanner',
    'download',
    'moments',
    'ai',
    'drive',
    'storage',
    'editor',
    'schedule',
    'uploader',
    'custom_platforms',
    'campaigns',
    'healer',
    'direct_upload',
  ]) {
    assert.ok(Object.hasOwn(exported, key), `Missing exported key: ${key}`);
  }
  assert.equal(exported.schedule.edit_start_time, '17:00');
  assert.equal(exported.schedule.upload_start_time, '07:00');
  assert.equal(exported.schedule.timezone, 'America/New_York');
  assert.equal(exported.editor.branding.watermark_bg_opacity, 0.78);
  assert.equal(exported.editor.facecam.creator_tag_bg_opacity, 0.7);
});
