import { forwardRef, type HTMLAttributes } from 'react';
import { cn } from '@/lib/utils';

export interface BadgeProps extends HTMLAttributes<HTMLSpanElement> {
  variant?: 'default' | 'success' | 'warning' | 'danger' | 'info' | 'outline';
  size?: 'sm' | 'md' | 'lg';
  dot?: boolean;
  removable?: boolean;
  onRemove?: () => void;
}

const variantStyles = {
  default: 'bg-semantic-bg-secondary text-foreground-secondary border border-border',
  success: 'bg-success-subtle text-success border border-success/20',
  warning: 'bg-warning-subtle text-warning border border-warning/20',
  danger: 'bg-danger-subtle text-danger border border-danger/20',
  info: 'bg-accent-subtle text-accent border border-accent/20',
  outline: 'bg-transparent text-foreground-secondary border border-border',
};

const sizeStyles = {
  sm: 'px-2 py-0.5 text-xs gap-1',
  md: 'px-2.5 py-1 text-xs gap-1.5',
  lg: 'px-3 py-1 text-sm gap-2',
};

export const Badge = forwardRef<HTMLSpanElement, BadgeProps>(
  (
    {
      className,
      variant = 'default',
      size = 'md',
      dot = false,
      removable = false,
      onRemove,
      children,
      ...props
    },
    ref
  ) => {
    return (
      <span
        ref={ref}
        className={cn(
          'inline-flex items-center font-medium rounded-full border',
          'transition-colors',
          variantStyles[variant],
          sizeStyles[size],
          removable && 'pr-1 cursor-pointer',
          className
        )}
        {...props}
      >
        {dot && (
          <span
            className={cn(
              'rounded-full flex-shrink-0',
              size === 'sm' && 'w-1.5 h-1.5',
              size === 'md' && 'w-2 h-2',
              size === 'lg' && 'w-2.5 h-2.5',
              variant === 'success' && 'bg-success',
              variant === 'warning' && 'bg-warning',
              variant === 'danger' && 'bg-danger',
              variant === 'info' && 'bg-accent',
              variant === 'default' && 'bg-foreground-tertiary',
              variant === 'outline' && 'bg-current'
            )}
            aria-hidden="true"
          />
        )}
        <span>{children}</span>
        {removable && onRemove && (
          <button
            type="button"
            onClick={onRemove}
            className={cn(
              'flex items-center justify-center rounded-full transition-colors',
              'hover:bg-black/10 hover:text-foreground',
              'focus:outline-none focus:ring-1 focus:ring-current',
              size === 'sm' && 'w-4 h-4 -mr-1',
              size === 'md' && 'w-5 h-5 -mr-1.5',
              size === 'lg' && 'w-6 h-6 -mr-2'
            )}
            aria-label="Remove"
          >
            <svg className="h-3 w-3" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        )}
      </span>
    );
  }
);

Badge.displayName = 'Badge';

export default Badge;