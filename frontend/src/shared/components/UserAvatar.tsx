import { cn } from '@/shared/utils/cn';

/** Up to two letters for a person without a picture: the first letters of the first two words, else the first two letters. */
export function avatarInitials(name: string | null | undefined): string {
  const words = (name ?? '').trim().split(/\s+/).filter(Boolean);
  if (words.length === 0) return '?';
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return (words[0][0] + words[1][0]).toUpperCase();
}

interface UserAvatarProps {
  url?: string | null;
  name?: string | null;
  /** Size, shape and ring: the same classes for the picture and the initials. */
  className?: string;
}

/**
 * The user's picture, or their initials when they have none. Nothing is loaded from another site: the page's
 * Content-Security-Policy allows images from this origin only (infrastructure/docker/nginx/default.conf).
 */
export function UserAvatar({ url, name, className }: UserAvatarProps) {
  const label = name || 'User';
  if (url) {
    return <img src={url} alt={label} className={cn('object-cover shrink-0', className)} referrerPolicy="no-referrer" />;
  }
  return (
    <span
      role="img"
      aria-label={label}
      className={cn('flex items-center justify-center shrink-0 bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-200 text-[10px] font-bold select-none', className)}
    >
      {avatarInitials(name)}
    </span>
  );
}
