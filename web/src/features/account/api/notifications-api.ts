/** Calls of the person's notifications (api/app/notifications/router.py). */
import { z } from "zod";

import { request } from "@/lib/api";
import type { PushAddress } from "@/lib/push";

const TIMEOUT_MS = 15_000;

const deviceSchema = z.object({
  id: z.string(),
  user_agent: z.string().nullable(),
  current: z.boolean(),
  created_at: z.string(),
  sent_at: z.string().nullable(),
});
export type NotifiedDevice = z.infer<typeof deviceSchema>;

const notificationsSchema = z.object({
  public_key: z.string().nullable(),
  kinds: z.array(
    z.object({
      key: z.string(),
      title: z.string(),
      sentence: z.string(),
      on: z.boolean(),
    }),
  ),
  devices: z.array(deviceSchema),
});
export type Notifications = z.infer<typeof notificationsSchema>;

/** Not under "me": a sign out forgets every other key (resetSession), and these are of one session. */
export const notificationsKey = ["notifications"] as const;

const PATH = "/me/notifications";

export const getNotifications = (
  signal?: AbortSignal,
): Promise<Notifications> =>
  request(PATH, {
    signal,
    timeoutMs: TIMEOUT_MS,
    validate: (body) => notificationsSchema.parse(body),
  });

export const putDevice = (address: PushAddress): Promise<{ id: string }> =>
  request(`${PATH}/devices`, {
    method: "PUT",
    body: address,
    timeoutMs: TIMEOUT_MS,
    validate: (body) => z.object({ id: z.string() }).parse(body),
  });

export const deleteDevice = (id: string): Promise<void> =>
  request(`${PATH}/devices/${id}`, {
    method: "DELETE",
    timeoutMs: TIMEOUT_MS,
  });

export const testDevice = (id: string): Promise<void> =>
  request(`${PATH}/devices/${id}/test`, {
    method: "POST",
    timeoutMs: TIMEOUT_MS,
  });

export const putKind = (key: string, on: boolean): Promise<void> =>
  request(`${PATH}/kinds/${key}`, {
    method: "PUT",
    body: { on },
    timeoutMs: TIMEOUT_MS,
  });
