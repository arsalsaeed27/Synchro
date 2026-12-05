/** Connect the live store to one run for as long as the calling component is mounted. */
import { useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';

import { streamUrl } from '@/api/config';
import { queryKeys } from '@/api/queryKeys';
import { useSession } from '@/api/session';

import { RunSocket } from './RunSocket';
import { useLive } from './store';

export function useRunStream(runId: number): void {
  const client = useQueryClient();

  useEffect(() => {
    useLive.getState().reset();
    const socket = new RunSocket(() => streamUrl(runId, useSession.getState().token ?? ''), {
      onMessage: (message) => {
        useLive.getState().apply(message, performance.now());
        // the REST copies of these are now out of date
        if (message.type === 'incident') {
          void client.invalidateQueries({ queryKey: queryKeys.incidents(runId) });
        } else if (message.type === 'run_end') {
          void client.invalidateQueries({ queryKey: queryKeys.runs });
        }
      },
      onConnection: (connection, note) => {
        useLive.getState().setConnection(connection, note);
      },
      onRejected: (detail) => {
        useLive.getState().countRejected();
        console.warn(`stream message ignored: ${detail}`);
      },
      onUnauthorized: () => {
        useSession.getState().signOut();
      },
    });
    socket.start();
    return () => {
      socket.close();
    };
  }, [runId, client]);
}
