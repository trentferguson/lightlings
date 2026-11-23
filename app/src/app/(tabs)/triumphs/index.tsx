// The Triumphs tab: your seals (complete every objective in one to earn its title),
// with room for more of "your legend" below - personal records (coming later) and a
// peek at your Collections shelf. A seal opens its own page (seal/[id].tsx).
import { router } from 'expo-router';
import { ActivityIndicator, Pressable, StyleSheet, View } from 'react-native';

import { ProgressBar } from '@/components/progress-bar';
import { ThemedText } from '@/components/themed-text';
import { TrinketSprite } from '@/components/trinket-sprite';
import { Card } from '@/components/ui/card';
import { Screen } from '@/components/ui/screen';
import { ScreenTitle } from '@/components/ui/screen-title';
import { SealEmblem } from '@/components/ui/seal-emblem';
import { SectionHeader } from '@/components/ui/section-header';
import { Tag } from '@/components/ui/tag';
import { Colors, Radius, Spacing } from '@/constants/theme';
import { useApiData } from '@/hooks/use-api-data';
import { api, type CollectionResponse, type Seal, type TriumphsResponse } from '@/lib/api';

type Data = { triumphs: TriumphsResponse; collection: CollectionResponse };

async function fetchData(): Promise<Data> {
  const [triumphs, collection] = await Promise.all([api.triumphs(), api.trinkets()]);
  return { triumphs, collection };
}

const PEEK = 4;

export default function TriumphsScreen() {
  const data = useApiData(fetchData);
  const triumphs = data.data?.triumphs;
  const collection = data.data?.collection;
  const sealsDone = triumphs?.seals.filter((s) => s.complete).length ?? 0;

  return (
    <Screen refreshing={data.refreshing} onRefresh={data.reload}>
      <ScreenTitle title="Triumphs" />

      {data.loading && <ActivityIndicator color={Colors.textSecondary} />}
      {data.error && (
        <ThemedText type="small" themeColor="danger">
          {data.error}
        </ThemedText>
      )}

      {triumphs && (
        <>
          <SectionHeader
            plain
            title="Seals"
            right={
              triumphs.seals.length > 0 && (
                <ThemedText type="small" themeColor="textMuted">
                  {sealsDone} of {triumphs.seals.length} earned
                </ThemedText>
              )
            }
          />
          {triumphs.seals.length === 0 ? (
            <Card>
              <ThemedText type="small" themeColor="textSecondary">
                No seals yet. Add some to content/triumphs/seals.yaml.
              </ThemedText>
            </Card>
          ) : (
            <Card style={styles.sealList}>
              {triumphs.seals.map((seal, i) => (
                <SealRow
                  key={seal.id}
                  seal={seal}
                  first={i === 0}
                  wearing={triumphs.title?.seal_id === seal.id}
                  onPress={() =>
                    router.push({ pathname: '/triumphs/seal/[id]', params: { id: seal.id } })
                  }
                />
              ))}
            </Card>
          )}
        </>
      )}

      <SectionHeader plain title="Personal records" right={<Tag label="Later" />} />
      <Card style={styles.later}>
        <ThemedText type="small" themeColor="textSecondary">
          Your fastest clears, and XP for beating them, are coming next.
        </ThemedText>
      </Card>

      {collection && (
        <Pressable
          onPress={() => router.push('/trinkets')}
          accessibilityRole="button"
          accessibilityLabel={`Collections, ${collection.found} of ${collection.total} found`}
          style={({ pressed }) => [styles.collection, pressed && styles.pressed]}>
          <SectionHeader
            plain
            title="Collections"
            right={
              <ThemedText type="small" themeColor="textMuted">
                {collection.found} of {collection.total} found ›
              </ThemedText>
            }
          />
          <View>
            <View style={styles.peek}>
              {collection.trinkets.slice(0, PEEK).map((t) => (
                <TrinketSprite key={t.id} trinket={t} scale={3} silhouette={!t.found} />
              ))}
            </View>
            <View style={styles.plankTop} />
            <View style={styles.plankFace} />
          </View>
        </Pressable>
      )}
    </Screen>
  );
}

function SealRow({
  seal,
  first,
  wearing,
  onPress,
}: {
  seal: Seal;
  first: boolean;
  wearing: boolean;
  onPress: () => void;
}) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={`${seal.name}, ${seal.completed} of ${seal.total} objectives${
        seal.complete ? ', complete' : ''
      }${wearing ? ', wearing its title' : ''}`}
      style={({ pressed }) => [styles.sealRow, pressed && styles.pressed]}>
      {!first && <View style={styles.divider} />}
      <SealEmblem icon={seal.icon} color={seal.color} size={44} dim={!seal.complete} />
      <View style={styles.sealBody}>
        <ThemedText type="heading" numberOfLines={1}>
          {seal.name}
        </ThemedText>
        {/* Same height either way, so finished and unfinished rows line up */}
        <View style={styles.sealFooter}>
          {seal.complete ? (
            <ThemedText type="label" style={{ color: seal.color }}>
              {wearing ? 'Wearing' : 'Title earned'}
            </ThemedText>
          ) : (
            <>
              <View style={styles.grow}>
                <ProgressBar value={seal.completed / seal.total} height={5} color={seal.color} />
              </View>
              <ThemedText type="pixel" themeColor="text" style={styles.smallPixel}>
                {seal.completed}/{seal.total}
              </ThemedText>
            </>
          )}
        </View>
      </View>
      <ThemedText type="heading" themeColor="textMuted">
        ›
      </ThemedText>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  sealList: { padding: 0, gap: 0 },
  sealRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.three,
    paddingVertical: Spacing.three - 4,
    paddingHorizontal: Spacing.three,
  },
  divider: {
    position: 'absolute',
    top: 0,
    left: Spacing.three,
    right: Spacing.three,
    height: StyleSheet.hairlineWidth,
    backgroundColor: Colors.border,
  },
  sealBody: { flex: 1, gap: Spacing.one + 2, minWidth: 0 },
  sealFooter: { height: 18, flexDirection: 'row', alignItems: 'center', gap: Spacing.two },
  grow: { flex: 1 },
  smallPixel: { fontSize: 15, lineHeight: 18 },
  later: { opacity: 0.6 },
  collection: { gap: Spacing.three },
  peek: {
    height: 68,
    flexDirection: 'row',
    alignItems: 'flex-end',
    justifyContent: 'space-around',
    paddingTop: Spacing.two,
    borderTopLeftRadius: Radius.md,
    borderTopRightRadius: Radius.md,
    experimental_backgroundImage: 'linear-gradient(180deg, #1A1C2E 0%, #12141F 100%)',
    backgroundColor: '#14162A',
  },
  plankTop: { height: 3, backgroundColor: '#6B5348' },
  plankFace: {
    height: 9,
    backgroundColor: '#43342F',
    borderBottomLeftRadius: Radius.sm,
    borderBottomRightRadius: Radius.sm,
  },
  pressed: { opacity: 0.7 },
});
