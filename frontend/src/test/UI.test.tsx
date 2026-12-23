import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import {
  AlertBanner,
  EmptyState,
  KpiCard,
  ReliabilityBadge,
  WorkloadBadge,
} from '../components/common/UI';
import { formatBytes, formatCurrency, formatNumber } from '../lib/api';

describe('Reusable UI Components', () => {
  it('renders KPI card title and value', () => {
    render(<KpiCard title="Net Revenue" value="£12,450" subtitle="Observed sales" />);
    expect(screen.getByText('Net Revenue')).toBeInTheDocument();
    expect(screen.getByText('£12,450')).toBeInTheDocument();
    expect(screen.getByText('Observed sales')).toBeInTheDocument();
  });

  it('renders reliability badges honestly', () => {
    render(
      <div>
        <ReliabilityBadge status="high" />
        <ReliabilityBadge status="insufficient_history" />
      </div>,
    );
    expect(screen.getByText('High Reliability')).toBeInTheDocument();
    expect(screen.getByText('Insufficient History')).toBeInTheDocument();
  });

  it('renders workload badges with green/amber/red semantics', () => {
    render(
      <div>
        <WorkloadBadge band="low" />
        <WorkloadBadge band="moderate" />
        <WorkloadBadge band="high" />
      </div>,
    );
    expect(screen.getByText('Low Workload')).toBeInTheDocument();
    expect(screen.getByText('Moderate Workload')).toBeInTheDocument();
    expect(screen.getByText('High Workload')).toBeInTheDocument();
  });

  it('renders empty state and alert banner', () => {
    render(
      <div>
        <EmptyState title="No Data" description="Upload a file to begin." />
        <AlertBanner variant="warning" title="Caution">Stock data missing</AlertBanner>
      </div>,
    );
    expect(screen.getByText('No Data')).toBeInTheDocument();
    expect(screen.getByText('Caution')).toBeInTheDocument();
    expect(screen.getByText('Stock data missing')).toBeInTheDocument();
  });
});

describe('Formatting utilities', () => {
  it('formats numbers, bytes, and currency safely', () => {
    expect(formatNumber(1234.5, 1)).toContain('1,234.5');
    expect(formatBytes(2048)).toBe('2.0 KB');
    expect(formatCurrency(500, 'GBP')).toContain('500');
    expect(formatCurrency(500, 'INR')).toContain('500');
    expect(formatCurrency(500, 'UNKNOWN')).toBe('500');
  });
});
