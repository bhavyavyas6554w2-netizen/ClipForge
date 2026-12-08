export type PlatformKey = 'youtube' | 'instagram' | 'facebook';

export interface ShowcaseClip {
  id: string;
  platform: PlatformKey;
  platformLabel: string;
  creator: string;
  handle: string;
  title: string;
  captionWords: string[];
  facecamLayout: string;
  fontName: string;
  viewsLabel: string;
  hookHoldLabel: string;
  slotLabel: string;
  gradient: string;
  accentColor: string;
  videoSrc: string;
}

export const HERO_SHOWCASE_CLIPS: ShowcaseClip[] = [
  {
    id: 'yt-clip',
    platform: 'youtube',
    platformLabel: 'YouTube Shorts',
    creator: 'IShowSpeed',
    handle: '@IShowSpeed',
    title: 'He Was A Cop The Whole Time!',
    captionWords: ['WAIT', 'FOR', 'THE', 'FINAL', 'SECOND!'],
    facecamLayout: 'Round PiP',
    fontName: 'Montserrat Captions',
    viewsLabel: '786.1K views',
    hookHoldLabel: '74.2% stayed',
    slotLabel: '07:00 Cclips/',
    gradient: 'from-red-600/35 via-zinc-900 to-black',
    accentColor: '#ef4444',
    videoSrc: 'videos/clip-1.mp4',
  },
  {
    id: 'ig-clip',
    platform: 'instagram',
    platformLabel: 'Instagram Reels',
    creator: 'IShowSpeed',
    handle: '@IShowSpeed',
    title: '1 Second Left Escape in GTA 6!',
    captionWords: ['1', 'SECOND', 'LEFT', 'ESCAPE', 'NOW!'],
    facecamLayout: 'Top Half Cam',
    fontName: 'Bangers',
    viewsLabel: '571.5K plays',
    hookHoldLabel: '24.5% skip rate',
    slotLabel: '07:10 Pclips/',
    gradient: 'from-pink-600/35 via-purple-950/50 to-black',
    accentColor: '#ec4899',
    videoSrc: 'videos/clip-2.mp4',
  },
  {
    id: 'fb-clip',
    platform: 'facebook',
    platformLabel: 'Facebook Reels',
    creator: 'IShowSpeed',
    handle: '@IShowSpeed',
    title: 'GTA 6 Million Dollar Challenge!',
    captionWords: ['MILLION', 'DOLLAR', 'CHALLENGE', 'WIN!'],
    facecamLayout: 'Left Split Cam',
    fontName: 'Cinzel',
    viewsLabel: '417.7K views',
    hookHoldLabel: '71.4% 3s hold',
    slotLabel: '07:20 Cclips/',
    gradient: 'from-blue-600/35 via-zinc-900 to-black',
    accentColor: '#3b82f6',
    videoSrc: 'videos/clip-3.mp4',
  },
];

export interface SourceCreator {
  name: string;
  handle: string;
  channelId: string;
  niche: string;
  avgScore: string;
  accent: string;
  initials: string;
  imageSrc: string;
}

export const SOURCE_CREATORS: SourceCreator[] = [
  {
    name: 'IShowSpeed',
    handle: '@IShowSpeed',
    channelId: 'UCWsDFcIhY2DBi3GB5uykGXA',
    niche: 'IRL & Gaming Reactions',
    avgScore: '0.94',
    accent: 'from-red-500/30 to-amber-500/20',
    initials: 'IS',
    imageSrc: 'creators/ishowspeed.jpg',
  },
  {
    name: 'MrBeast Gaming',
    handle: '@MrBeastGaming',
    channelId: 'UCIPPMRA040LQr5QPyJEbmXA',
    niche: 'Challenge & Minecraft',
    avgScore: '0.91',
    accent: 'from-sky-500/30 to-indigo-500/20',
    initials: 'MB',
    imageSrc: 'creators/mrbeast-gaming.jpg',
  },
  {
    name: 'Mikecrack',
    handle: '@Mikecrack',
    channelId: 'UCqJ5zFEED1hWs0KNQCQuYdQ',
    niche: 'LATAM Gaming Comedy',
    avgScore: '0.89',
    accent: 'from-amber-500/30 to-orange-500/20',
    initials: 'MK',
    imageSrc: 'creators/mikecrack.jpg',
  },
  {
    name: 'JuegaGerman',
    handle: '@JuegaGerman',
    channelId: 'UCYiGq8XF7YQD00x7wAd62Zg',
    niche: 'Variety Reactions',
    avgScore: '0.87',
    accent: 'from-emerald-500/30 to-teal-500/20',
    initials: 'JG',
    imageSrc: 'creators/juegagerman.jpg',
  },
  {
    name: 'Jess No Limit',
    handle: '@JessNoLimit',
    channelId: 'UCvh1at6xpV1ytYOAzxmqUsA',
    niche: 'SEA Mobile Esports',
    avgScore: '0.86',
    accent: 'from-violet-500/30 to-purple-500/20',
    initials: 'JN',
    imageSrc: 'creators/jess-no-limit.jpg',
  },
  {
    name: 'Techno Gamerz',
    handle: '@TechnoGamerzOfficial',
    channelId: 'UCX8pnu3DYUnx8qy8V_c6oHg',
    niche: 'GTA & Story Gaming',
    avgScore: '0.86',
    accent: 'from-amber-500/30 to-yellow-500/20',
    initials: 'TG',
    imageSrc: 'creators/techno-gamerz.jpg',
  },
  {
    name: 'Fernanfloo',
    handle: '@Fernanfloo',
    channelId: 'UCV4xOVpbcV8SdueDCOxLXtQ',
    niche: 'Classic Viral Clips',
    avgScore: '0.85',
    accent: 'from-lime-500/30 to-emerald-500/20',
    initials: 'FF',
    imageSrc: 'creators/fernanfloo.jpg',
  },
  {
    name: 'Total Gaming',
    handle: '@TotalGaming093',
    channelId: 'UC5c9VlYTSvDGyyIDBrNVBkw',
    niche: 'Battle Royale & Commentary',
    avgScore: '0.83',
    accent: 'from-orange-500/30 to-red-500/20',
    initials: 'TA',
    imageSrc: 'creators/total-gaming.jpg',
  },
  {
    name: 'TheDonato',
    handle: '@TheDonato',
    channelId: 'UCaHEdZtk6k7SVP-umnzifmQ',
    niche: 'Battle Royale Highlights',
    avgScore: '0.82',
    accent: 'from-rose-500/30 to-pink-500/20',
    initials: 'TD',
    imageSrc: 'creators/thedonato.jpg',
  },
];

export type MarqueeIconKey =
  | 'youtube'
  | 'instagram'
  | 'facebook'
  | 'drive'
  | 'freellm'
  | 'gmail'
  | 'rss';

export interface MarqueeStackItem {
  label: string;
  icon: MarqueeIconKey;
}

export const MARQUEE_STACK_ITEMS: MarqueeStackItem[] = [
  { label: 'YouTube Data API v3', icon: 'youtube' },
  { label: 'YouTube Analytics API', icon: 'youtube' },
  { label: 'Instagram Graph API', icon: 'instagram' },
  { label: 'Facebook Graph API', icon: 'facebook' },
  { label: 'Google Drive API', icon: 'drive' },
  { label: 'FreeLLM API', icon: 'freellm' },
  { label: 'Gmail Alert API', icon: 'gmail' },
  { label: 'YouTube RSS Feeds', icon: 'rss' },
];

export interface ScheduleMilestone {
  time: string;
  phase: string;
  title: string;
  detail: string;
  folder: string;
}

export const DAILY_AUTOMATION_TIMELINE: ScheduleMilestone[] = [
  {
    time: '05:00',
    phase: 'Scan & Chunk',
    title: '24h RSS channel scan + 1h FFmpeg chunks',
    detail: 'Checks your configured YouTube channels via Atom RSS + yt-dlp without burning YouTube search quota, then segments long VODs.',
    folder: 'temp/chunks/',
  },
  {
    time: '05:35',
    phase: 'Best Moments',
    title: 'Librosa audio peaks + Whisper + FreeLLM ranking',
    detail: 'Scores excitement spikes, extracts 20–60s vertical candidates into Drive Aclips/, and ranks the Top-6 clips.',
    folder: 'Drive: Aclips/',
  },
  {
    time: '06:15',
    phase: 'Auto-Edit',
    title: 'Facecam detect + 20-font subtitles + ClipForge end card',
    detail: 'Applies your configured layout (Round, Square, Split), animated captions, and watermark pill into Cclips/.',
    folder: 'Drive: Cclips/',
  },
  {
    time: '07:00',
    phase: 'Upload #1–#3',
    title: '10-minute cadence across YT, IG & Facebook',
    detail: 'Starts at 07:00 AM with 50/50 split: fresh Cclips/ paired with oldest Pclips/ backlog items.',
    folder: 'YT + IG + FB',
  },
  {
    time: '07:50',
    phase: 'Daily Cap',
    title: '6/day cap enforced + overflow moved to Pclips/',
    detail: 'Extra edited clips beyond 6/day move safely to Pclips/ with queued_at timestamps for tomorrow.',
    folder: 'Drive: Pclips/',
  },
  {
    time: '08:00',
    phase: 'Backlog Guard',
    title: '7-day aging check + Gmail email alert',
    detail: 'Sends a Gmail alert if any clip waits 7+ days in Pclips/, and updates analytics telemetry.',
    folder: 'Gmail Alert',
  },
];

export const FAQ_ITEMS = [
  {
    q: 'How does "Use this template" work for my own channels?',
    a: 'Click "Use this template" on GitHub to spin up your own private repository. Add your Google Drive, YouTube OAuth, Meta Graph API, FreeLLM, and Gmail alert secrets in GitHub Settings, then customize everything from the included ClipForge Studio UI.',
  },
  {
    q: 'Does scanning YouTube channels burn daily YouTube API quota?',
    a: 'No. ClipForge uses zero-quota YouTube channel Atom RSS feeds combined with yt-dlp metadata checks to detect new uploads and ended livestreams from the last 24 hours, saving your YouTube Data API quota strictly for Shorts uploads and Analytics.',
  },
  {
    q: 'What happens if a source video has no facecam?',
    a: 'MediaPipe BlazeFace + OpenCV samples multiple frames to detect whether a static webcam overlay exists. If no facecam is found, ClipForge cleanly skips the facecam overlay instead of forcing a broken crop.',
  },
  {
    q: 'Why connect an external VPS alongside GitHub Actions?',
    a: 'GitHub Actions triggers the 5 AM edit window, 7 AM upload cadence, and 8 AM backlog check on schedule, while heavier FFmpeg rendering, Whisper speech-to-text, and MediaPipe processing can offload over SSH to your Linux VPS via scripts/vps_runner.sh.',
  },
  {
    q: 'Can I preview analytics for YouTube, Instagram, and Facebook in one place?',
    a: 'Yes. The private ClipForge Studio app includes a full Analytics & Insights suite with a combined Total view plus dedicated YouTube Studio, Instagram Insights, and Meta Business Suite dashboards.',
  },
];
