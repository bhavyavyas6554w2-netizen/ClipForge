import { useEffect, useState } from 'react';
import { Navbar } from './components/Navbar';
import { HeroSection } from './components/HeroSection';
import { CreatorsAndWalkthrough } from './components/CreatorsAndWalkthrough';
import { ScheduleRulerAndDeploy } from './components/ScheduleRulerAndDeploy';
import { StudioPreviewModal } from './components/StudioPreviewModal';
import { Footer, type ThemeMode } from './components/Footer';

const THEME_STORAGE_KEY = 'clipforge_landing_theme';

function resolveTheme(mode: ThemeMode): 'dark' | 'light' {
  if (mode === 'light' || mode === 'dark') return mode;
  if (typeof window !== 'undefined' && window.matchMedia) {
    return window.matchMedia('(prefers-color-scheme: light)').matches
      ? 'light'
      : 'dark';
  }
  return 'dark';
}

export function App() {
  const [themeMode, setThemeMode] = useState<ThemeMode>(() => {
    try {
      const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
      if (saved === 'light' || saved === 'dark' || saved === 'system') {
        return saved;
      }
    } catch {
      // Ignore storage access errors in private contexts
    }
    return 'dark';
  });

  const [studioModalOpen, setStudioModalOpen] = useState(false);

  useEffect(() => {
    const applyResolvedTheme = () => {
      const resolved = resolveTheme(themeMode);
      const root = document.documentElement;
      root.dataset.theme = resolved;
      root.classList.toggle('dark', resolved === 'dark');
    };

    applyResolvedTheme();

    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, themeMode);
    } catch {
      // Ignore storage errors
    }

    if (themeMode !== 'system' || !window.matchMedia) return undefined;
    const mq = window.matchMedia('(prefers-color-scheme: light)');
    const onSystemChange = () => applyResolvedTheme();
    mq.addEventListener('change', onSystemChange);
    return () => mq.removeEventListener('change', onSystemChange);
  }, [themeMode]);

  const scrollToSection = (id: string) => {
    const target = document.getElementById(id);
    if (target) {
      target.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };

  return (
    <div id="top" className="cf-surface min-h-screen antialiased">
      <Navbar
        onOpenStudioPreview={() => setStudioModalOpen(true)}
        onScrollToSection={scrollToSection}
      />

      <main>
        <HeroSection
          onOpenStudioPreview={() => setStudioModalOpen(true)}
          onUseTemplate={() => scrollToSection('deploy')}
        />

        <CreatorsAndWalkthrough
          onOpenStudioPreview={() => setStudioModalOpen(true)}
          onUseTemplate={() => scrollToSection('deploy')}
        />

        <ScheduleRulerAndDeploy
          onOpenStudioPreview={() => setStudioModalOpen(true)}
        />
      </main>

      <Footer
        themeMode={themeMode}
        onThemeChange={setThemeMode}
        onOpenStudioPreview={() => setStudioModalOpen(true)}
      />

      <StudioPreviewModal
        open={studioModalOpen}
        onClose={() => setStudioModalOpen(false)}
      />
    </div>
  );
}

export default App;
