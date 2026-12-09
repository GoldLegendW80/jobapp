import { useQuery } from "@tanstack/react-query";

import { applicationKey, getApplication, type Application } from "./apply-api";
import { agentAsked, lateAfterSend, wallStopOf } from "../helpers/agent-wait";

/**
 * A36: whether this application stopped because nobody came to a sign in or an account page. The
 * kind of the ask is in the detail only (the cache the posting's page and the cards share), read
 * only for the two states that can carry it.
 */
export function useWallStop(application: Application) {
  const candidate = agentAsked(application) || lateAfterSend(application);
  const detail = useQuery({
    queryKey: applicationKey(application.id),
    queryFn: ({ signal }) => getApplication(application.id, signal),
    enabled: candidate,
  });
  return candidate && detail.data?.id === application.id
    ? wallStopOf(application, detail.data.question, detail.data.chat)
    : null;
}
