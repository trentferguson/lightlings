// Settings > Notifications: a placeholder. None of these exist yet - the page is here so
// the layout is settled and the list isn't forgotten.
import { SettingsGroup, SettingsPage, SettingsRow } from '@/components/settings-ui';

const KINDS = [
  { title: 'Back from expeditions', detail: 'When a fireteam gets home', on: true },
  { title: 'A new wish', detail: 'When your companion wishes for something', on: true },
  { title: 'Bounty complete', detail: 'Ready to claim for Bond', on: false },
  { title: 'Weekly reset', detail: 'New bounties every Tuesday', on: false },
];

export default function NotificationsScreen() {
  return (
    <SettingsPage
      back="Settings"
      title="Notifications"
      intro="A nudge from your companions now and then. Never more than a few a day.">
      <SettingsGroup label="Tell me when">
        {KINDS.map((kind) => (
          <SettingsRow
            key={kind.title}
            title={kind.title}
            detail={kind.detail}
            toggle={{ value: kind.on }}
            soon
          />
        ))}
      </SettingsGroup>

      <SettingsGroup
        label="Quiet hours"
        footer="You can also turn notifications off for Lightlings in your phone's settings.">
        <SettingsRow title="Don't notify" value="10 pm – 8 am" soon />
      </SettingsGroup>
    </SettingsPage>
  );
}
