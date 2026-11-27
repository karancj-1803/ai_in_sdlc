import React from 'react';
import { Sun, Moon } from 'lucide-react';

const ThemeToggle = ({ theme, setTheme }) => {
  const isDark = theme === 'dark';

  return (
    <button
      type="button"
      aria-label="Toggle light and dark mode"
      onClick={() => setTheme(isDark ? 'light' : 'dark')}
      className="relative inline-flex h-7 w-12 items-center rounded-full border transition-all duration-300 ease-out  border-slate-300 bg-slate-200 dark:border-slate-700 dark:bg-slate-800"
    >
      <span
        className={`absolute left-1 flex h-5 w-5 items-center justify-center rounded-full bg-white text-slate-700 shadow-sm transition-transform duration-300 ease-out ${isDark ? 'translate-x-5' : 'translate-x-0'} dark:bg-slate-900 dark:text-slate-200`}
      >
        {isDark ? <Moon className="w-3 h-3" /> : <Sun className="w-3 h-3" />}
      </span>
    </button>
  );
};

export default ThemeToggle;
