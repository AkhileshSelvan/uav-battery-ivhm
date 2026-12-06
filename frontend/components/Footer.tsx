export function Footer() {
  return (
    <footer className="mt-1 flex flex-wrap items-center justify-center gap-x-3 gap-y-1 pb-2 text-xs text-ink-mute print:hidden">
      <span>Degradation monitoring</span>
      <span aria-hidden>·</span>
      <span>LightGBM + TreeSHAP</span>
      <span aria-hidden>·</span>
      <span>12S UAV Pack Digital Twin</span>
      <span aria-hidden>·</span>
      <span>KIT Li-ion Aging Dataset v2</span>
    </footer>
  );
}
