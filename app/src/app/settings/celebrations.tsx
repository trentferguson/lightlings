// Settings > Celebrations: which popups play. Anything turned off is still marked seen,
// so it never piles up and replays if you turn it back on.
import { SettingsGroup, SettingsPage, SettingsRow } from '@/components/settings-ui';
import { setDeviceSetting, useDeviceSetting, type DeviceSettings } from '@/lib/device-settings';

const KINDS: { setting: keyof DeviceSettings; title: string; detail: string }[] = [
  { setting: 'celebrateLevel', title: 'Level up', detail: 'Also where new companions are announced' },
  { setting: 'celebrateBond', title: 'Bond up', detail: 'A companion earns another heart' },
  { setting: 'celebrateSeal', title: 'Seal complete', detail: 'A new title to wear' },
];

export default function CelebrationsScreen() {
  return (
    <SettingsPage
      back="Settings"
      title="Celebrations"
      intro="The popups for big moments. Turn off the ones you'd rather skip.">
      <SettingsGroup
        label="Celebrate when"
        footer="Expedition reports show their own Bond ups either way.">
        {KINDS.map((kind) => (
          <KindRow key={kind.setting} {...kind} />
        ))}
      </SettingsGroup>
    </SettingsPage>
  );
}

function KindRow({ setting, title, detail }: (typeof KINDS)[number]) {
  const on = useDeviceSetting(setting);
  return (
    <SettingsRow
      title={title}
      detail={detail}
      toggle={{ value: on, onChange: (value) => setDeviceSetting(setting, value) }}
    />
  );
}
