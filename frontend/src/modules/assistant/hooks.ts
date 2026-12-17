import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { assistantKeys, deleteConversation, isOffered, listConversations } from '@/api/assistant/assistant';
import { useCan } from '@/core/permissions/useCan';

/** Whether to show the assistant at all: the person's role has it, and the service answers for them. */
export function useAssistantOffered(): boolean {
  const allowed = useCan('assistant.use');
  const offered = useQuery({
    queryKey: assistantKeys.offered,
    queryFn: ({ signal }) => isOffered(signal),
    enabled: allowed,
    staleTime: 10 * 60_000,
    refetchOnWindowFocus: false,
  });
  return allowed && offered.data === true;
}

export const useConversations = (enabled: boolean) =>
  useQuery({ queryKey: assistantKeys.conversations, queryFn: ({ signal }) => listConversations(signal), enabled, staleTime: 0 });

export function useDeleteConversation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: deleteConversation,
    onSettled: () => client.invalidateQueries({ queryKey: assistantKeys.conversations }),
  });
}
