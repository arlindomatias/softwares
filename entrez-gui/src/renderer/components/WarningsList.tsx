// src/renderer/components/WarningsList.tsx
// Accessible list of parser/execution warnings attached to any result. Each
// distinct warning is shown once.

interface WarningsListProps {
  warnings: string[];
}

export function WarningsList({ warnings }: WarningsListProps): JSX.Element | null {
  const distinct = Array.from(new Set(warnings));
  if (distinct.length === 0) return null;
  return (
    <div className="banner banner-warning" role="status">
      <strong>Warnings</strong>
      <ul className="warning-list">
        {distinct.map((warning) => (
          <li key={warning}>{warning}</li>
        ))}
      </ul>
    </div>
  );
}
