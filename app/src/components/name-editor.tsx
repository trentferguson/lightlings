// The companion's name on Customize, with a pencil to rename it. Tapping the
// pencil turns the name into a text field; Save keeps it, Cancel drops it, and
// a renamed companion can go back to its species name ("Engram").
import { SymbolView } from 'expo-symbols';
import { useState } from 'react';
import { Pressable, StyleSheet, TextInput, View } from 'react-native';

import { ThemedText } from '@/components/themed-text';
import { PillButton } from '@/components/ui/pill-button';
import { Colors, Fonts, Spacing } from '@/constants/theme';
import type { CompanionData } from '@/lib/api';

type Props = {
  companion: CompanionData;
  maxLength: number;
  busy: boolean;
  onSave: (name: string | null) => void;
};

export function NameEditor({ companion, maxLength, busy, onSave }: Props) {
  const [draft, setDraft] = useState<string | null>(null);
  const editing = draft !== null;
  const renamed = companion.name !== companion.species;

  const save = (name: string | null) => {
    setDraft(null);
    const cleaned = name?.trim() ?? null;
    if ((cleaned || companion.species) === companion.name) return;
    onSave(cleaned || null);
  };

  if (!editing) {
    return (
      <View style={styles.row}>
        <ThemedText type="subtitle" numberOfLines={1} style={styles.shrink}>
          {companion.name}
        </ThemedText>
        <Pressable
          onPress={() => setDraft(companion.name)}
          hitSlop={10}
          accessibilityRole="button"
          accessibilityLabel={`Rename ${companion.name}`}
          style={({ pressed }) => [styles.pencil, pressed && styles.pressed]}>
          <SymbolView
            name={{ ios: 'pencil', android: 'edit', web: 'edit' }}
            size={12}
            weight="bold"
            tintColor={Colors.arc}
          />
        </Pressable>
      </View>
    );
  }

  return (
    <View style={styles.editor}>
      <TextInput
        value={draft}
        onChangeText={setDraft}
        maxLength={maxLength}
        autoFocus
        selectTextOnFocus
        autoCorrect={false}
        returnKeyType="done"
        onSubmitEditing={() => save(draft)}
        placeholder={companion.species}
        placeholderTextColor={Colors.textMuted}
        accessibilityLabel={`New name for ${companion.name}`}
        style={styles.input}
      />
      <ThemedText type="small" themeColor="textMuted">
        <ThemedText type="pixel" themeColor="textSecondary" style={styles.count}>
          {draft.length}/{maxLength}
        </ThemedText>
        {renamed && ` · leave it blank to go back to ${companion.species}`}
      </ThemedText>
      <View style={styles.buttons}>
        <PillButton label="Cancel" variant="ghost" onPress={() => setDraft(null)} small />
        <PillButton label="Save" onPress={() => save(draft)} busy={busy} small />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two, maxWidth: '100%' },
  shrink: { flexShrink: 1 },
  pencil: {
    width: 24,
    height: 24,
    borderRadius: 12,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 1,
    borderColor: `${Colors.arc}55`,
    backgroundColor: `${Colors.arc}1A`,
  },
  editor: { alignItems: 'center', gap: Spacing.two, alignSelf: 'stretch' },
  input: {
    alignSelf: 'stretch',
    textAlign: 'center',
    fontFamily: Fonts.heading,
    fontSize: 26,
    lineHeight: 32,
    color: Colors.text,
    paddingVertical: Spacing.one,
    borderBottomWidth: 2,
    borderBottomColor: Colors.arc,
  },
  count: { fontSize: 15, lineHeight: 18 },
  buttons: { flexDirection: 'row', gap: Spacing.two },
  pressed: { opacity: 0.6, transform: [{ scale: 0.94 }] },
});
