import type React from 'react';
import { useEffect, useRef } from 'react';
import { useCurrentUser } from '@/core/auth/useCurrentUser';
import { findActiveMembership } from '@/core/permissions/access';
import { MemberSelect } from '@/modules/production/work/pickers';

interface Props {
  projectId: string;
  value: string;
  onChange: (userId: string) => void;
  error?: string;
}

/** Who made the version: the caller, when they are a member of the chosen project, until they choose someone else. */
export const ArtistSelect: React.FC<Props> = ({ projectId, value, onChange, error }) => {
  const { user } = useCurrentUser();
  const me = user && projectId && findActiveMembership(user, projectId) ? user : null;
  const filledFor = useRef('');
  useEffect(() => {
    if (!user || filledFor.current === projectId) return;
    filledFor.current = projectId;
    onChange(me?.id ?? ''); // an artist of another project would be refused
  }, [user, me, projectId, onChange]);
  return <MemberSelect projectId={projectId || undefined} value={value} onChange={onChange} label="Artist" error={error} self={me ? { user_id: me.id, label: me.display_name || me.email } : undefined} />;
};
