import { useEffect, useState } from 'react';

export default function useTheme() {
  // Follow the saved choice, else the system setting, so a refresh never flips the theme.
  const [theme, setTheme] = useState(() => (
    localStorage.getItem('theme')
    || (window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark')
  ));
  useEffect(() => { localStorage.setItem('theme', theme); }, [theme]);
  const isDarkTheme = theme === 'dark';

  // Theme lives on <html> so the CSS variables in index.css swap in one step.
  // 'theme-switching' suppresses transitions for that frame, so nothing fades
  // through a half-themed state.
  useEffect(() => {
    const root = document.documentElement;
    root.classList.add('theme-switching');
    root.classList.toggle('dark', isDarkTheme);
    const id = requestAnimationFrame(() => requestAnimationFrame(() => root.classList.remove('theme-switching')));
    return () => cancelAnimationFrame(id);
  }, [isDarkTheme]);

  return [theme, setTheme, isDarkTheme];
}
