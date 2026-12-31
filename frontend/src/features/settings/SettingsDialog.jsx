import React, { useEffect, useState } from 'react';
import Modal from '../../components/Modal';
import ThemedSelect from '../../components/ThemedSelect';
import { Loader2, Save, X } from 'lucide-react';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000';

const editableValues = (groups) => Object.fromEntries(
  (groups || []).flatMap((group) => group.settings || [])
    .filter((setting) => !setting.secret)
    .map((setting) => [setting.key, setting.value ?? ''])
);

let settingsRequest;
const loadApplicationSettings = () => {
  if (!settingsRequest) {
    settingsRequest = fetch(`${API_BASE_URL}/api/v1/settings`)
      .then(async (response) => {
        const data = await response.json();
        if (!response.ok) throw new Error(data?.detail || 'Could not load settings.');
        return data;
      })
      .finally(() => { settingsRequest = null; });
  }
  return settingsRequest;
};

const SettingsDialog = ({ onClose }) => {
  const [groups, setGroups] = useState([]);
  const [values, setValues] = useState({});
  const [clearSecrets, setClearSecrets] = useState([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const loadSettings = async () => {
      try {
        const data = await loadApplicationSettings();
        if (cancelled) return;
        setGroups(data.groups || []);
        setValues(editableValues(data.groups));
      } catch (requestError) {
        if (!cancelled) {
          setError(typeof requestError.message === 'string' ? requestError.message : 'Could not load settings.');
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    loadSettings();
    return () => { cancelled = true; };
  }, []);

  const saveSettings = async (event) => {
    event.preventDefault();
    setSaving(true);
    setError('');
    setSaved(false);
    const secretValues = Object.fromEntries(
      Object.entries(values).filter(([key, value]) => (
        groups.flatMap((group) => group.settings || [])
          .some((setting) => setting.key === key && setting.secret) && value
      ))
    );
    try {
      const response = await fetch(`${API_BASE_URL}/api/v1/settings`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          values: { ...values, ...secretValues },
          clear_secrets: clearSecrets
        })
      });
      const data = await response.json();
      if (!response.ok) {
        const detail = data?.detail;
        const validationErrors = detail?.errors
          ? Object.entries(detail.errors).map(([key, message]) => `${key}: ${message}`).join(' ')
          : '';
        throw new Error(validationErrors || detail?.message || detail || 'Could not save settings.');
      }
      setGroups(data.groups || []);
      setValues(editableValues(data.groups));
      setClearSecrets([]);
      setSaved(true);
    } catch (requestError) {
      setError(typeof requestError.message === 'string' ? requestError.message : 'Could not save settings.');
    } finally {
      setSaving(false);
    }
  };

  const renderField = (setting) => {
    const value = setting.secret ? (values[setting.key] || '') : (values[setting.key] ?? '');
    const updateValue = (nextValue) => {
      setValues((previous) => ({ ...previous, [setting.key]: nextValue }));
      if (setting.secret && nextValue) {
        setClearSecrets((previous) => previous.filter((key) => key !== setting.key));
      }
      setSaved(false);
    };
    const commonProps = {
      id: `setting-${setting.key}`,
      value,
      onChange: (event) => updateValue(event.target.value),
      className: 'mt-1 h-10 w-full rounded-xl border border-line-strong bg-bg px-3 text-sm text-fg outline-none focus:border-accent'
    };

    return (
      <div key={setting.key} className="min-w-0">
        <label id={`setting-${setting.key}-label`} htmlFor={`setting-${setting.key}`} className="block text-sm font-medium text-fg">
          {setting.label}
        </label>
        {setting.description && <p className="mt-0.5 text-xs text-fg-muted">{setting.description}</p>}
        {setting.kind === 'boolean' ? (
          <button
            type="button"
            id={`setting-${setting.key}`}
            role="switch"
            aria-label={setting.label}
            aria-checked={Boolean(value)}
            onClick={() => updateValue(!value)}
            className={`mt-2 inline-flex h-7 w-12 items-center rounded-full p-1 transition-colors ${value ? 'bg-accent-solid' : 'bg-line-strong'}`}
          >
            <span className={`h-5 w-5 rounded-full bg-surface shadow transition-transform ${value ? 'translate-x-5' : 'translate-x-0'}`} />
          </button>
        ) : setting.kind === 'select' ? (
          <div className="mt-1">
            <ThemedSelect
              labelledBy={`setting-${setting.key}-label`}
              value={value}
              options={(setting.choices || []).map((choice) => ({ value: choice, label: choice }))}
              onChange={updateValue}
            />
          </div>
        ) : (
          <input
            {...commonProps}
            type={setting.secret ? 'password' : setting.kind === 'integer' || setting.kind === 'number' ? 'number' : setting.kind === 'url' ? 'url' : 'text'}
            min={setting.minimum}
            max={setting.maximum}
            step={setting.kind === 'number' ? 'any' : '1'}
            autoComplete={setting.secret ? 'new-password' : 'off'}
            placeholder={setting.secret
              ? (setting.configured ? 'Saved in local .env; leave blank to keep' : 'Not configured')
              : ''}
          />
        )}
        {setting.secret && setting.configured && (
          <label className="mt-2 inline-flex items-center gap-2 text-xs text-fg-muted">
            <input
              type="checkbox"
              checked={clearSecrets.includes(setting.key)}
              onChange={(event) => setClearSecrets((previous) => (
                event.target.checked
                  ? [...previous, setting.key]
                  : previous.filter((key) => key !== setting.key)
              ))}
            />
            Clear saved value
          </label>
        )}
      </div>
    );
  };

  return (
    <Modal
      className="items-center justify-center bg-black/55 p-3 sm:p-6"
      role="presentation"
      onMouseDown={(event) => { if (event.target === event.currentTarget && !saving) onClose(); }}
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="settings-dialog-title"
        className="modal-panel flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-line bg-surface shadow-2xl"
      >
        <header className="flex items-start justify-between gap-4 border-b border-line px-5 py-4">
          <div>
            <h2 id="settings-dialog-title" className="text-lg font-semibold text-fg">Application settings</h2>
            <p className="mt-1 text-sm text-fg-muted">
              Changes apply to new runs. Secrets are saved locally and never displayed after saving.
            </p>
          </div>
          <button type="button" onClick={onClose} disabled={saving} aria-label="Close settings" className="rounded-full p-2 text-fg-muted hover:bg-surface-2 hover:text-fg">
            <X size={18} aria-hidden="true" />
          </button>
        </header>

        <form onSubmit={saveSettings} className="flex min-h-0 flex-1 flex-col">
          <div className="min-h-0 flex-1 space-y-6 overflow-y-auto px-5 py-5 [scrollbar-gutter:stable]">
            {loading ? (
              <p className="flex items-center gap-2 text-sm text-fg-muted" role="status">
                <Loader2 size={16} className="animate-spin" aria-hidden="true" /> Loading settings…
              </p>
            ) : groups.map((group) => (
              <fieldset key={group.name}>
                <legend className="mb-3 text-sm font-semibold text-fg">{group.name}</legend>
                <div className="grid gap-4 sm:grid-cols-2">{(group.settings || []).map(renderField)}</div>
              </fieldset>
            ))}
            {error && <p role="alert" className="rounded-xl border border-danger/30 bg-danger-soft px-3 py-2 text-sm text-danger">{error}</p>}
            {saved && <p role="status" className="text-sm font-medium text-ok">Settings saved. They will be used for new runs.</p>}
          </div>
          <footer className="flex justify-end gap-2 border-t border-line px-5 py-4">
            <button type="button" onClick={onClose} disabled={saving} className="h-10 rounded-full border border-line-strong px-4 text-sm font-medium text-fg hover:bg-surface-2">
              Close
            </button>
            <button type="submit" disabled={loading || saving || groups.length === 0} className="inline-flex h-10 items-center gap-2 rounded-full bg-accent-solid px-4 text-sm font-semibold text-on-accent hover:bg-accent-solid-hover disabled:cursor-wait disabled:opacity-60">
              {saving ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />}
              {saving ? 'Saving…' : 'Save settings'}
            </button>
          </footer>
        </form>
      </section>
    </Modal>
  );
};

export default SettingsDialog;
