import { BellRing } from "lucide-react";
import { Fragment, useId } from "react";

import { LoadError } from "@/components/blocks/load-error";
import { SettingsSection } from "@/components/shared/profile/settings-frame";
import { Button } from "@/components/ui/button";
import {
  Field,
  FieldContent,
  FieldDescription,
  FieldGroup,
  FieldLabel,
  FieldLegend,
  FieldSet,
} from "@/components/ui/field";
import {
  Item,
  ItemActions,
  ItemContent,
  ItemDescription,
  ItemGroup,
  ItemSeparator,
  ItemTitle,
} from "@/components/ui/item";
import { Spinner } from "@/components/ui/spinner";
import { Switch } from "@/components/ui/switch";
import type {
  NotifiedDevice,
  Notifications,
} from "@/features/account/api/notifications-api";
import {
  NotAllowed,
  useNotifications,
  useRemoveDevice,
  useSetKind,
  useTestNotification,
  useTurnOffHere,
  useTurnOnHere,
} from "@/features/account/api/use-notifications";
import { deviceName } from "@/features/account/helpers/device-name";
import { useInstallWay } from "@/hooks/use-pwa";
import { usePushPermission } from "@/hooks/use-push";
import { describeError, isApiError } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { pushSupported } from "@/lib/push";

const IOS =
  "On an iPhone or iPad, notifications come with the installed app: add jobapp to your Home Screen, open it from there, then turn them on here.";
const UNSUPPORTED =
  "This browser cannot show notifications. Open jobapp in another one, or in the installed app.";
const NOT_READY = "Notifications are not set up on this server yet.";
const BLOCKED =
  "This browser blocks the notifications of jobapp. Allow them in its settings for this site, then come back here.";
const DISMISSED =
  "Notifications stay off: your browser was not allowed to show them.";
const REFUSED =
  "This browser could not turn notifications on. Check that its settings let websites send messages, then try again.";

function whyNot(error: unknown): string {
  if (error instanceof NotAllowed) return DISMISSED;
  return isApiError(error) ? describeError(error) : REFUSED;
}

/** Account page, "Notifications": on or off in this browser, what to tell, and where else. */
export function NotificationsCard() {
  const query = useNotifications();
  const devices = query.data?.devices ?? [];
  const others = devices.filter((device) => !device.current);
  return (
    <div id="notifications">
      <SettingsSection
        title="Notifications"
        description="On this device, even when jobapp is closed: when an application waits for you, and when something you asked for is done."
      >
        {query.isPending ? (
          <p className="flex items-center gap-2 text-sm text-muted-foreground">
            <Spinner aria-hidden="true" role={undefined} />
            Loading your notifications.
          </p>
        ) : query.data ? (
          <>
            <ThisDevice
              serverKey={query.data.public_key}
              device={devices.find((device) => device.current)}
            />
            {devices.length > 0 ? <Kinds kinds={query.data.kinds} /> : null}
            {others.length > 0 ? <OtherDevices devices={others} /> : null}
          </>
        ) : (
          <LoadError query={query}>
            Your notifications could not be read.
          </LoadError>
        )}
      </SettingsSection>
    </div>
  );
}

function ThisDevice({
  serverKey,
  device,
}: {
  serverKey: string | null;
  device: NotifiedDevice | undefined;
}) {
  const permission = usePushPermission();
  const installWay = useInstallWay();
  const turnOn = useTurnOnHere();
  // Here and not in OnHere: why a test failed stays said once the server forgot this device.
  const test = useTestNotification();
  const supported = pushSupported();
  if (supported && device && permission === "granted")
    return <OnHere device={device} test={test} />;
  const reason = !supported
    ? installWay === "ios"
      ? IOS
      : UNSUPPORTED
    : serverKey === null
      ? NOT_READY
      : permission === "denied"
        ? BLOCKED
        : null;
  if (reason !== null || serverKey === null)
    return <p className="text-sm">{reason}</p>;
  return (
    <div className="flex flex-col items-start gap-2">
      <Button
        disabled={turnOn.isPending}
        aria-busy={turnOn.isPending}
        onClick={() => {
          test.reset();
          turnOn.mutate(serverKey);
        }}
      >
        {turnOn.isPending ? (
          <Spinner aria-hidden="true" role={undefined} />
        ) : (
          <BellRing aria-hidden="true" />
        )}
        Turn on notifications
      </Button>
      {turnOn.isError ? <Failed>{whyNot(turnOn.error)}</Failed> : null}
      {test.isError ? <Failed>{describeError(test.error)}</Failed> : null}
    </div>
  );
}

function OnHere({
  device,
  test,
}: {
  device: NotifiedDevice;
  test: ReturnType<typeof useTestNotification>;
}) {
  const turnOff = useTurnOffHere();
  const failed = turnOff.error ?? test.error;
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm">
        On for this device, for as long as you stay signed in here.
      </p>
      <div className="flex flex-wrap gap-2">
        <Button
          variant="outline"
          disabled={test.isPending || turnOff.isPending}
          onClick={() => {
            test.mutate(device.id);
          }}
        >
          Send a test
        </Button>
        <Button
          variant="outline"
          disabled={turnOff.isPending}
          onClick={() => {
            test.reset();
            turnOff.mutate(device.id);
          }}
        >
          Turn off on this device
        </Button>
      </div>
      {test.isSuccess ? (
        <p role="status" className="text-sm text-muted-foreground">
          The test arrives within about 10 seconds. If it does not, look at the
          notification settings of this device.
        </p>
      ) : null}
      {failed ? <Failed>{describeError(failed)}</Failed> : null}
    </div>
  );
}

function Kinds({ kinds }: { kinds: Notifications["kinds"] }) {
  const id = useId();
  const save = useSetKind();
  return (
    <FieldSet className="gap-3">
      <FieldLegend variant="label">
        What to tell you, on every device
      </FieldLegend>
      <FieldGroup className="gap-3">
        {kinds.map((kind) => (
          <Field key={kind.key} orientation="horizontal" className="gap-2">
            <Switch
              id={`${id}-${kind.key}`}
              checked={
                save.isPending && save.variables.key === kind.key
                  ? save.variables.on
                  : kind.on
              }
              disabled={save.isPending}
              aria-describedby={`${id}-${kind.key}-text`}
              onCheckedChange={(on) => {
                save.mutate({ key: kind.key, on });
              }}
            />
            <FieldContent className="gap-0.5">
              <FieldLabel htmlFor={`${id}-${kind.key}`}>
                {kind.title}
              </FieldLabel>
              <FieldDescription id={`${id}-${kind.key}-text`}>
                {kind.sentence}
              </FieldDescription>
            </FieldContent>
          </Field>
        ))}
      </FieldGroup>
      {save.isError ? <Failed>{describeError(save.error)}</Failed> : null}
    </FieldSet>
  );
}

function OtherDevices({ devices }: { devices: NotifiedDevice[] }) {
  const id = useId();
  const remove = useRemoveDevice();
  return (
    <div className="flex flex-col gap-1">
      <h3 id={id} className="text-sm font-medium">
        Your other devices
      </h3>
      <ItemGroup aria-labelledby={id}>
        {devices.map((device, index) => {
          const name = deviceName(device.user_agent);
          return (
            <Fragment key={device.id}>
              {index > 0 ? <ItemSeparator /> : null}
              <Item role="listitem" className="rounded-none px-0 py-2">
                <ItemContent className="min-w-0 gap-0">
                  <ItemTitle>{name}</ItemTitle>
                  <ItemDescription className="text-xs">
                    Since {formatDate(device.created_at)}
                  </ItemDescription>
                </ItemContent>
                <ItemActions>
                  <Button
                    variant="outline"
                    size="sm"
                    aria-label={`Remove ${name}`}
                    disabled={remove.isPending}
                    onClick={() => {
                      remove.mutate(device.id);
                    }}
                  >
                    Remove
                  </Button>
                </ItemActions>
              </Item>
            </Fragment>
          );
        })}
      </ItemGroup>
      {remove.isError ? <Failed>{describeError(remove.error)}</Failed> : null}
    </div>
  );
}

function Failed({ children }: { children: string }) {
  return (
    <p role="alert" className="text-sm text-destructive">
      {children}
    </p>
  );
}
