package com.mcpbuilder.telemetry;

/** A refusal or invalid request. The message is safe to show to the requester. */
public final class TelemetryException extends RuntimeException {
   public TelemetryException(String message) {
      super(message);
   }
}
