// Each poll contains the entire cycle. Keep only a cursor, never a second queue of samples.
export class IvlPlayback {
  private id?: string;
  private shown = 0;
  private total = 0;
  private frame?: number;
  private due = 0;
  private spacing = 0;

  update(id: string, total: number, show: (count: number) => void) {
    if (this.id !== id || total < this.total) {
      this.cancel();
      // On entry the screen may already have a long measurement history.
      this.shown = this.id === undefined ? total : 0;
      this.id = id;
      this.due = 0;
      show(this.shown);
    }
    this.total = total;
    if (this.shown === total) return;

    // Spread a batch across the poll interval. A late frame still adds just one point.
    this.spacing = Math.min(40, 100 / (total - this.shown));
    if (this.frame !== undefined) return;
    const advance = (now: number) => {
      this.frame = undefined;
      if (now >= this.due) {
        this.due = Math.max(now, this.due + this.spacing);
        if (this.due === now) this.due += this.spacing;
        show(++this.shown);
      }
      if (this.shown < this.total) this.frame = requestAnimationFrame(advance);
    };
    this.frame = requestAnimationFrame(advance);
  }

  cancel() {
    if (this.frame !== undefined) cancelAnimationFrame(this.frame);
    this.frame = undefined;
  }
}
