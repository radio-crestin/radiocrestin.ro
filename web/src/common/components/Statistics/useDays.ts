import { useEffect, useState } from "react";
import { romanianHour } from "./chart";
import { loadDays, type IDays } from "./days";

const CLOCK_INTERVAL = 30 * 1000;

/**
 * The time of day in Romania (null on the server, whose clock is the build's)
 * and the listeners of yesterday and today, asked for once `isReady` and again
 * at every new hour. `failed`: they were asked for and didn't come.
 */
export default function useDays(isReady: boolean) {
  const [hour, setHour] = useState<number | null>(null);
  const [days, setDays] = useState<IDays | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const update = () => setHour(romanianHour(new Date()));
    update();
    const timer = setInterval(update, CLOCK_INTERVAL);
    return () => clearInterval(timer);
  }, []);

  const fullHour = hour === null ? null : Math.floor(hour);
  useEffect(() => {
    if (!isReady || fullHour === null) return;
    let current = true;
    loadDays(new Date()).then((loaded) => {
      if (!current) return;
      if (loaded) setDays(loaded);
      setFailed(!loaded);
    });
    return () => {
      current = false;
    };
  }, [isReady, fullHour]);

  return { hour, days, failed };
}
