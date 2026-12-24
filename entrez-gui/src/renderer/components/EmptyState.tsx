// src/renderer/components/EmptyState.tsx
// Consistent empty-state placeholder for result areas.

import type { ReactNode } from 'react';

interface EmptyStateProps {
  message: string;
  children?: ReactNode;
}

export function EmptyState({ message, children }: EmptyStateProps): JSX.Element {
  return (
    <div className="empty-state">
      <p>{message}</p>
      {children}
    </div>
  );
}
