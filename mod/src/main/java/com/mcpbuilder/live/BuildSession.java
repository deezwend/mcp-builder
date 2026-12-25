package com.mcpbuilder.live;

import java.util.HashMap;
import java.util.Map;

/**
 * Consecutive jobs that belong together. An agent sends a house as dozens of tool calls, each a job of its own; the
 * players should hear about the house once. A session starts with the first job (or the first progress an agent
 * reports) and ends when nothing has happened for a while, or when the agent reports 100 % and the queue is empty.
 *
 * <p>Cells that did not come out as planned are remembered until the end, because a later job often repairs them.
 *
 * @param <P> position
 * @param <S> planned state
 */
public final class BuildSession<P, S> {
   /** Smaller sessions (one door turned round) are not worth a message to everybody. */
   public static final int ANNOUNCE_FROM_BLOCKS = 10;
   private final Map<P, S> open = new HashMap<>();
   private boolean active;
   private boolean finishRequested;
   private long startedAt;
   private long lastAt;
   private long workedUntil;
   private int jobs;
   private long blocks;
   private int failedCommands;
   private int unchecked;
   private int cancelled;
   private long sentBefore;
   private long totalBefore;
   private int agentProgress = -1;
   private String stage = "";
   private Box box;

   public enum Kind {
      BUILD,
      UNDO,
      /** Block data, displays, removed entities: keeps the session going, says nothing about blocks. */
      OTHER
   }

   public enum Outcome {
      COMPLETE,
      /** Some blocks are not in the world as planned, or commands failed. */
      INCOMPLETE,
      /** Everything that could be looked at is right, but some chunks were not loaded. */
      UNCHECKED,
      CANCELLED
   }

   /**
    * How one job ended.
    *
    * @param blocks         blocks it meant to change
    * @param wrong          cells that are not as planned
    * @param verified       the world was compared with the plan
    * @param failedCommands commands the server refused; counts only when nothing was compared
    */
   public record Finished<P, S>(Kind kind, boolean cancelled, long blocks, Map<P, S> wrong, boolean verified, int unchecked,
                                int failedCommands, int commandsSent, Box box) {
   }

   /** @param wrong cells still wrong at the end */
   public record Summary(Outcome outcome, long blocks, int wrong, int failedCommands, int unchecked, int cancelledJobs, int jobs,
                         long millis, Box box) {
      public boolean worthTelling() {
         return this.blocks + this.wrong >= ANNOUNCE_FROM_BLOCKS;
      }

      /** Fanfare and particles are for builds that really stand. */
      public boolean celebrate() {
         return this.outcome == Outcome.COMPLETE && this.worthTelling();
      }
   }

   public interface World<P, S> {
      /** Whether the planned state stands there now; false when that cannot be seen. */
      boolean landed(P pos, S planned);
   }

   private void begin(long now) {
      if (!this.active) {
         this.reset();
         this.active = true;
         this.startedAt = now;
         this.workedUntil = now;
      }

      this.lastAt = now;
   }

   private void reset() {
      this.open.clear();
      this.active = false;
      this.finishRequested = false;
      this.jobs = 0;
      this.blocks = 0;
      this.failedCommands = 0;
      this.unchecked = 0;
      this.cancelled = 0;
      this.sentBefore = 0;
      this.totalBefore = 0;
      this.agentProgress = -1;
      this.stage = "";
      this.box = null;
   }

   /** Something is being sent or waits in the queue; the idle clock stands still. */
   public void working(long now) {
      this.begin(now);
      this.workedUntil = now;
   }

   /**
    * @param planned the cells of the job; what an earlier job left wrong there is judged by this job now
    */
   public void finished(Finished<P, S> job, Iterable<P> planned, long now) {
      this.working(now);
      this.jobs++;
      this.sentBefore += job.commandsSent();
      this.totalBefore += job.commandsSent();
      if (planned != null && !job.cancelled()) {
         planned.forEach(this.open::remove);
      }

      if (job.cancelled()) {
         if (job.kind() != Kind.OTHER) {
            this.cancelled++;
         }

         return;
      }

      if (job.kind() == Kind.UNDO) {
         this.blocks = Math.max(0, this.blocks - (job.blocks() - job.wrong().size()));
         return;
      }

      this.open.putAll(job.wrong());
      this.unchecked += job.unchecked();
      if (!job.verified()) {
         this.failedCommands += job.failedCommands();
      }

      if (job.kind() == Kind.BUILD) {
         // Building goes on after a cancelled job, so the session is not a stopped one.
         this.cancelled = 0;
         this.blocks += job.blocks() - job.wrong().size();
         if (job.box() != null) {
            this.box = job.box().union(this.box);
         }
      }
   }

   /** The agent said how far it is. */
   public void agentProgress(int percent, String stage, long now) {
      this.begin(now);
      if (stage != null) {
         this.stage = stage;
      }

      if (percent >= 0) {
         this.agentProgress = Math.min(100, percent);
         this.finishRequested = percent >= 100;
      }
   }

   /** What the agent said about its progress no longer holds. */
   public void agentCleared() {
      this.agentProgress = -1;
      this.stage = "";
      this.finishRequested = false;
   }

   /**
    * Ends the session if it is time.
    *
    * @param busy  jobs are running, waiting or paused
    * @param world to look once more at the cells that were wrong
    * @return what to announce, or null while the session goes on (or there is none)
    */
   public Summary tick(long now, boolean busy, long idleMillis, World<P, S> world) {
      if (!this.active) {
         return null;
      }

      if (busy) {
         this.lastAt = now;
         return null;
      }

      if (!this.finishRequested && now - this.lastAt < idleMillis) {
         return null;
      }

      int remembered = this.open.size();
      this.open.entrySet().removeIf(e -> world.landed(e.getKey(), e.getValue()));
      this.blocks += remembered - this.open.size();
      Outcome outcome = this.cancelled > 0 ? Outcome.CANCELLED
         : !this.open.isEmpty() || this.failedCommands > 0 ? Outcome.INCOMPLETE
         : this.unchecked > 0 ? Outcome.UNCHECKED : Outcome.COMPLETE;
      Summary summary = new Summary(outcome, this.blocks, this.open.size(), this.failedCommands, this.unchecked, this.cancelled, this.jobs,
         this.workedUntil - this.startedAt, this.box);
      this.reset();
      return summary;
   }

   /** The world is gone; nothing is announced. */
   public void abandon() {
      this.reset();
   }

   public boolean active() {
      return this.active;
   }

   public int jobs() {
      return this.jobs;
   }

   public long blocks() {
      return this.blocks;
   }

   /** The agent describes this session itself, so its words are shown even between two jobs. */
   public boolean agentLed() {
      return this.agentProgress >= 0 || !this.stage.isEmpty();
   }

   public String stage() {
      return this.stage;
   }

   /**
    * How far the session is. What the agent says counts, because only it knows how much is still to come. Otherwise
    * it is the share of all commands known so far, over every job of the session, so a new job does not begin at 0.
    *
    * @param sent    of the running job
    * @param pending all commands of the running and waiting jobs, sent or not
    * @return -1 when nobody knows: nothing is running and the agent gave no number
    */
   public int percent(long sent, long pending) {
      if (this.agentProgress >= 0) {
         return this.agentProgress;
      }

      long total = this.totalBefore + pending;
      return pending <= 0 ? -1 : (int)Math.min(100, (this.sentBefore + sent) * 100 / total);
   }
}
