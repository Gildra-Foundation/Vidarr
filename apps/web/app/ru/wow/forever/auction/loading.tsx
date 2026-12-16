import { ForeverLoading } from "@/components/wow/forever/shared/ForeverLoading";

export default function Loading() {
  return <ForeverLoading lang="ru" page="classes" title="Подбор экипировки" variant="rows" count={5} />;
}
