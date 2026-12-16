// src/renderer/components/LoadingBlock.tsx
// Loading/progress indicator. Uses the native <progress> element so no
// inline style is needed for the meter (CSP forbids style attributes).

interface LoadingBlockProps {
  message: string;
  percent?: number;
}

export function LoadingBlock({ message, percent }: LoadingBlockProps): JSX.Element {
  return (
    <div className="loading-block" role="status" aria-live="polite">
      <span>{message}</span>
      <progress
        className="progress"
        max={100}
        value={typeof percent === 'number' ? percent : undefined}
      />
      {typeof percent === 'number' && <span className="muted">{percent}%</span>}
    </div>
  );
}
