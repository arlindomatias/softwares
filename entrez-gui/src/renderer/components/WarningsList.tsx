// src/renderer/components/WarningsList.tsx
// Accessible list of parser/execution warnings attached to any result.

interface WarningsListProps {
  warnings: string[];
}

export function WarningsList({ warnings }: WarningsListProps): JSX.Element | null {
  if (warnings.length === 0) return null;
  return (
    <div className="banner banner-warning" role="status">
      <strong>Warnings</strong>
      <ul className="warning-list">
        {warnings.map((warning) => (
          <li key={warning}>{warning}</li>
        ))}
      </ul>
    </div>
  );
}
