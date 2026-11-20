// The Triumphs tab: your seals (complete every objective in one to earn its title),
// with room for more of "your legend" below - personal records (coming later) and a
// peek at your Collections shelf. A seal opens its own page (seal/[id].tsx).
import { router } from 'expo-router';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, View } from 'react-native';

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

const SEAL_CARD_WIDTH = 132;
const PEEK = 4;

export default function TriumphsScreen() {
  const data = useApiData(fetchData);
  const triumphs = data.data?.triumphs;
  const collection = data.data?.collection;
  const sealsDone = triumphs?.seals.filter((s) => s.complete).length ?? 0;

  return (
    <Screen refreshing={data.refreshing} onRefresh={data.reload}>
      <ScreenTitle
        title="Triumphs"
        right={
          triumphs && (
            <Tag
              label={`${sealsDone}/${triumphs.seals.length} seals`}
              color={Colors.accent}
            />
          )
        }
      />

      {data.loading && <ActivityIndicator color={Colors.textSecondary} />}
      {data.error && (
        <ThemedText type="small" themeColor="danger">
          {data.error}
        </ThemedText>
      )}

      {triumphs && (
        <>
          <SectionHeader title="Seals" />
          {triumphs.seals.length === 0 ? (
            <Card>
              <ThemedText type="small" themeColor="textSecondary">
                No seals yet. Add some to content/triumphs/seals.yaml.
              </ThemedText>
            </Card>
          ) : (
            // Bleeds to the screen edges so cards scroll in from the side
            <ScrollView
              horizontal
              showsHorizontalScrollIndicator={false}
              style={styles.sealRow}
              contentContainerStyle={styles.sealRowContent}>
              {triumphs.seals.map((seal) => (
                <SealCard
                  key={seal.id}
                  seal={seal}
                  wearing={triumphs.title?.seal_id === seal.id}
                  onPress={() =>
                    router.push({ pathname: '/triumphs/seal/[id]', params: { id: seal.id } })
                  }
                />
              ))}
            </ScrollView>
          )}
        </>
      )}

      <Card style={styles.later}>
        <SectionHeader
          title="Personal records"
          color={Colors.arc}
          right={<Tag label="Later" />}
        />
        <ThemedText type="small" themeColor="textSecondary">
          Your fastest clears, and XP for beating them, are coming next.
        </ThemedText>
      </Card>

      {collection && (
        <Pressable
          onPress={() => router.push('/trinkets')}
          accessibilityRole="button"
          accessibilityLabel={`Collections, ${collection.found} of ${collection.total} found`}
          style={({ pressed }) => pressed && styles.pressed}>
          <Card style={styles.collection}>
            <SectionHeader
              title="Collections"
              color="#F2C44D"
              right={
                <ThemedText type="small" themeColor="textSecondary">
                  <ThemedText type="pixel" themeColor="text">
                    {collection.found}/{collection.total}
                  </ThemedText>{' '}
                  found ›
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
          </Card>
        </Pressable>
      )}
    </Screen>
  );
}

function SealCard({ seal, wearing, onPress }: { seal: Seal; wearing: boolean; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={`${seal.name}, ${seal.completed} of ${seal.total} objectives${
        seal.complete ? ', complete' : ''
      }${wearing ? ', wearing its title' : ''}`}
      style={({ pressed }) => pressed && styles.pressed}>
      <Card
        style={[
          styles.sealCard,
          seal.complete && {
            borderColor: `${seal.color}88`,
            experimental_backgroundImage: `linear-gradient(180deg, ${seal.color}1F 0%, ${Colors.backgroundElement} 100%)`,
          },
        ]}>
        <SealEmblem icon={seal.icon} color={seal.color} size={56} dim={!seal.complete} />
        <ThemedText type="heading" numberOfLines={1} style={styles.center}>
          {seal.name}
        </ThemedText>
        {/* One fixed-height line either way, so finished and unfinished cards
            stay the same size */}
        <View style={styles.sealFooter}>
          {seal.complete ? (
            <ThemedText type="label" style={{ color: seal.color }}>
              {wearing ? 'Wearing' : 'Title earned'}
            </ThemedText>
          ) : (
            <View style={styles.sealProgress}>
              <View style={styles.grow}>
                <ProgressBar value={seal.completed / seal.total} height={5} color={seal.color} />
              </View>
              <ThemedText type="pixel" themeColor="text" style={styles.smallPixel}>
                {seal.completed}/{seal.total}
              </ThemedText>
            </View>
          )}
        </View>
      </Card>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  sealRow: { marginHorizontal: -Spacing.three },
  sealRowContent: { gap: Spacing.three - 4, paddingHorizontal: Spacing.three, paddingVertical: 2 },
  sealCard: {
    width: SEAL_CARD_WIDTH,
    alignItems: 'center',
    gap: Spacing.two,
    paddingVertical: Spacing.three,
    paddingHorizontal: Spacing.two + 2,
  },
  sealFooter: { alignSelf: 'stretch', height: 18, alignItems: 'center', justifyContent: 'center' },
  sealProgress: { alignSelf: 'stretch', flexDirection: 'row', alignItems: 'center', gap: Spacing.two },
  grow: { flex: 1 },
  smallPixel: { fontSize: 15, lineHeight: 18 },
  center: { textAlign: 'center' },
  later: { opacity: 0.6, gap: Spacing.two },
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
