import styles from "./characterUpgrades.module.css";

/** Holds the active tool's place while its code loads, so the tab does not jump open. */
export function CharacterUpgradesSkeleton({ plaqueClassName }: { plaqueClassName?: string }) {
  return <div className={plaqueClassName} aria-hidden="true">
    <div className={styles.skeleton}>
      <i className={styles.skeletonTitle} />
      {[0, 1, 2].map((index) => <span key={index}><i /><b /></span>)}
    </div>
  </div>;
}
