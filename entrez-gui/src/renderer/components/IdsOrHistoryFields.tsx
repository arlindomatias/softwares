// src/renderer/components/IdsOrHistoryFields.tsx
// Shared input block for "explicit IDs or saved NCBI history session",
// driven by useIdsOrHistoryForm. Errors appear after the field is touched;
// the parent disables submission while invalid.

import type { IdsOrHistoryForm } from '../hooks/useIdsOrHistoryForm';

interface IdsOrHistoryFieldsProps {
  idPrefix: string;
  form: IdsOrHistoryForm;
}

export function IdsOrHistoryFields({ idPrefix, form }: IdsOrHistoryFieldsProps): JSX.Element {
  const modeName = `${idPrefix}-input-mode`;

  return (
    <fieldset className="fieldset">
      <legend className="legend">Input source</legend>

      <div className="radio-row">
        <label className="radio-field">
          <input
            type="radio"
            name={modeName}
            checked={form.mode === 'ids'}
            onChange={() => form.setMode('ids')}
          />
          <span>Explicit IDs</span>
        </label>
        <label className="radio-field">
          <input
            type="radio"
            name={modeName}
            checked={form.mode === 'history'}
            onChange={() => form.setMode('history')}
          />
          <span>NCBI history session</span>
        </label>
      </div>

      {form.mode === 'ids' ? (
        <label className="field" htmlFor={`${idPrefix}-ids`}>
          <span className="field-label">IDs</span>
          <textarea
            id={`${idPrefix}-ids`}
            className="field-textarea"
            rows={4}
            spellCheck={false}
            value={form.idsText}
            aria-describedby={`${idPrefix}-ids-hint`}
            aria-invalid={form.idsTouched && form.idsError !== null}
            onChange={(event) => form.setIdsText(event.target.value)}
            onBlur={form.markIdsTouched}
          />
          <span className="field-hint" id={`${idPrefix}-ids-hint`}>
            Separate IDs with commas, spaces, or newlines.
          </span>
          {form.idsTouched && form.idsError && (
            <span className="field-error" role="alert">
              {form.idsError}
            </span>
          )}
        </label>
      ) : (
        <label className="field" htmlFor={`${idPrefix}-session`}>
          <span className="field-label">History session</span>
          <select
            id={`${idPrefix}-session`}
            className="field-select"
            value={form.historyId}
            aria-invalid={form.historyTouched && form.historyError !== null}
            onChange={(event) => form.setHistoryId(event.target.value)}
            onBlur={form.markHistoryTouched}
          >
            <option value="">Choose a session…</option>
            {form.sessionOptions.map((option) => (
              <option key={option.id} value={option.id}>
                {option.label}
              </option>
            ))}
          </select>
          <span className="field-hint">
            NCBI sessions come from a search with history enabled or from an epost upload.
          </span>
          {form.historyTouched && form.historyError && (
            <span className="field-error" role="alert">
              {form.historyError}
            </span>
          )}
        </label>
      )}
    </fieldset>
  );
}
