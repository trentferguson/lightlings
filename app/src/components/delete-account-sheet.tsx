// "Delete your account?" from Settings: what goes, what Bungie keeps, and a way out.
// A sheet instead of an alert so the list of what's lost is readable.
import * as Haptics from 'expo-haptics';
import type { ReactNode } from 'react';
import { useState } from 'react';
import { Modal, Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Companion } from '@/components/companion';
import { CHICKEN } from '@/components/onboarding';
import { ThemedText } from '@/components/themed-text';
import { DiamondCheck } from '@/components/ui/diamond-check';
import { PillButton } from '@/components/ui/pill-button';
import { PixelHeart } from '@/components/ui/pixel-heart';
import { PixelStar } from '@/components/ui/pixel-star';
import { Colors, Radius, Spacing } from '@/constants/theme';
import { deleteAccount } from '@/lib/auth';

export function DeleteAccountSheet({ visible, onClose }: { visible: boolean; onClose: () => void }) {
  const bottom = useSafeAreaInsets().bottom;
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const confirm = async () => {
    Haptics.notificationAsync(Haptics.NotificationFeedbackType.Warning);
    setDeleting(true);
    setError(null);
    try {
      // Signs out on success, which takes the app back to the welcome screen
      await deleteAccount();
    } catch {
      setError("Couldn't delete your account. Check your connection and try again.");
      setDeleting(false);
    }
  };

  return (
    <Modal visible={visible} transparent animationType="slide" onRequestClose={onClose}>
      <View style={styles.backdrop}>
        <Pressable
          style={StyleSheet.absoluteFill}
          onPress={deleting ? undefined : onClose}
          accessibilityLabel="Keep my account"
        />
        <View
          style={[styles.sheet, { paddingBottom: Spacing.four + bottom }]}
          accessibilityViewIsModal>
          <View style={styles.grabber} />
          <View style={styles.head}>
            <View style={styles.flipped}>
              <Companion companion={CHICKEN} scale={1} />
            </View>
            <View style={styles.headText}>
              <ThemedText type="subtitle">Delete your account?</ThemedText>
              <ThemedText type="small" themeColor="textSecondary">
                This can&apos;t be undone. Signing in again later starts a brand-new account.
              </ThemedText>
            </View>
          </View>

          <View style={styles.lost}>
            <ThemedText type="label" themeColor="textMuted">
              Gone for good
            </ThemedText>
            <Lost icon={<PixelHeart fill={1} scale={2} />}>
              Your companions, their Bond, names and looks
            </Lost>
            <Lost icon={<PixelStar scale={2} />}>Expeditions, trinkets and titles</Lost>
            <Lost icon={<DiamondCheck checked />}>Checklist items you ticked by hand</Lost>
          </View>

          <ThemedText type="small" themeColor="textSecondary">
            Your Destiny data stays with Bungie. To fully disconnect, also remove Lightlings from
            the authorized apps in your Bungie.net settings.
          </ThemedText>

          {error && (
            <ThemedText type="small" themeColor="danger">
              {error}
            </ThemedText>
          )}
          <View style={styles.actions}>
            <PillButton
              label="Delete everything"
              onPress={confirm}
              busy={deleting}
              color={Colors.danger}
              textColor="#3A0F08"
            />
            <PillButton label="Keep my account" variant="ghost" onPress={onClose} disabled={deleting} />
          </View>
        </View>
      </View>
    </Modal>
  );
}

function Lost({ icon, children }: { icon: ReactNode; children: string }) {
  return (
    <View style={styles.lostRow}>
      <View style={styles.lostIcon}>{icon}</View>
      <ThemedText type="small" style={styles.flex}>
        {children}
      </ThemedText>
    </View>
  );
}

const styles = StyleSheet.create({
  backdrop: { flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(5,6,12,0.6)' },
  sheet: {
    gap: Spacing.three,
    paddingHorizontal: Spacing.four,
    paddingTop: Spacing.two + 2,
    borderTopLeftRadius: Radius.xl,
    borderTopRightRadius: Radius.xl,
    backgroundColor: Colors.backgroundElement,
  },
  grabber: {
    alignSelf: 'center',
    width: 40,
    height: 5,
    borderRadius: 3,
    backgroundColor: '#3A3F57',
  },
  head: { flexDirection: 'row', alignItems: 'center', gap: Spacing.three - 2 },
  headText: { flex: 1, gap: Spacing.one },
  flipped: { transform: [{ scaleX: -1 }] },
  lost: {
    gap: Spacing.two + 2,
    padding: Spacing.three,
    borderRadius: Radius.md + 2,
    backgroundColor: Colors.background,
  },
  lostRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two + 2 },
  lostIcon: { width: 16, alignItems: 'center' },
  flex: { flex: 1 },
  actions: { gap: Spacing.two, marginTop: Spacing.one },
});
