import { MutationCache, QueryClient } from '@tanstack/react-query';

import { toast } from '@/components/toasts';

import { NetworkError, UnauthorizedError, errorMessage } from './errors';

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        // a 4xx will not get better by asking again; an unreachable server might
        retry: (failures, error) => error instanceof NetworkError && failures < 2,
        refetchOnWindowFocus: false,
        staleTime: 5000,
      },
    },
    mutationCache: new MutationCache({
      onError: (error, _variables, _context, mutation) => {
        // a 401 already leads to the login page
        if (mutation.meta?.quiet || error instanceof UnauthorizedError) return;
        toast.error(errorMessage(error));
      },
    }),
  });
}
