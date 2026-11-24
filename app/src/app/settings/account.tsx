// Settings > Account: who you're signed in as, and (hosted only) signing out or
// deleting the account - a level down, so nobody taps them by accident.
import { useState } from 'react';
import { Alert } from 'react-native';

import { DeleteAccountSheet } from '@/components/delete-account-sheet';
import { SettingsGroup, SettingsPage, SettingsRow } from '@/components/settings-ui';
import { useApiData } from '@/hooks/use-api-data';
import { api } from '@/lib/api';
import { signOut, signOutEverywhere } from '@/lib/auth';
import { useAuthStatus } from '@/lib/session';

export default function AccountScreen() {
  const hosted = useAuthStatus() === 'signed-in';
  const account = useApiData(api.account);
  const [deleting, setDeleting] = useState(false);
  const info = account.data;

  const confirmSignOutEverywhere = () => {
    Alert.alert(
      'Sign out on every device?',
      'Any phone signed in to this account will need to sign in again, this one too.',
      [
        { text: 'Cancel', style: 'cancel' },
        {
          text: 'Sign out everywhere',
          style: 'destructive',
          onPress: () => {
            signOutEverywhere().catch(() =>
              Alert.alert("Couldn't sign out everywhere", 'Check your connection and try again.'),
            );
          },
        },
      ],
    );
  };

  return (
    <SettingsPage back="Settings" title="Account">
      <SettingsGroup>
        <SettingsRow title="Bungie name" value={info?.display_name ?? '-'} />
        <SettingsRow title="Platform" value={info?.platform ?? '-'} />
        <SettingsRow
          title="Tracking since"
          detail="Runs after this earn Bond"
          value={info?.tracking_started_at ? longDate(info.tracking_started_at) : 'Not yet'}
        />
      </SettingsGroup>

      {hosted ? (
        <>
          <SettingsGroup footer="Signing out keeps everything. Sign in again and your companions are right where you left them.">
            <SettingsRow title="Sign out" tone="arc" onPress={signOut} />
            <SettingsRow title="Sign out on every device" tone="arc" onPress={confirmSignOutEverywhere} />
          </SettingsGroup>

          <SettingsGroup
            danger
            footer="Deletes your companions, Bond, expeditions and trinkets for good. Your Destiny data stays with Bungie.">
            <SettingsRow title="Delete account" tone="danger" onPress={() => setDeleting(true)} />
          </SettingsGroup>
          <DeleteAccountSheet visible={deleting} onClose={() => setDeleting(false)} />
        </>
      ) : (
        <SettingsGroup footer="This app talks to your own server. Linking a different Bungie account happens there: python -m lightlings auth">
          <SettingsRow title="Server" value="Self-hosted" />
        </SettingsGroup>
      )}
    </SettingsPage>
  );
}

function longDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  });
}
