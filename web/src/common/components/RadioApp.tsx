import React, { useContext, useEffect, useMemo, useRef } from "react";
import { ContextProvider } from "@/context/ContextProvider";
import { ToastContainer } from "react-toastify";
import NoInternetConnection from "@/components/NoInternetConnection";
import useUpdateContextMetadata from "@/hooks/useUpdateStationsMetadata";
import useFavouriteStations from "@/hooks/useFavouriteStations";
import HeaderHomepage from "@/components/HeaderHomepage";
import Header from "@/components/Header";
import SharedSong from "@/components/SharedSong";
import Stations from "@/components/Stations";
import DownloadAppBanner from "@/components/DownloadAppBanner";
import FooterLinks from "@/components/FooterLinks";
import RadioPlayer from "@/components/RadioPlayer";
import { AnnouncementsProvider } from "@/components/Announcements";
import { StoriesProvider } from "@/components/Story/StoriesBar";
import type { StoryBubble } from "@/utils/stories";
import type { IAnnouncementsSnapshot } from "@/models/Announcement";
import StationReviewsSection from "@/components/Reviews/StationReviewsSection";
import type { InitialReviews } from "@/components/Reviews/reviewPages";
import { Context } from "@/context/ContextProvider";
import type { IStation } from "@/models/Station";
import { initPostHog } from "@/utils/events";
import { setAppPlace } from "@/utils/appBar";
import { getPrepaintFavouriteStations } from "@/utils/prepaintFavourites";
import { stationTitle } from "@/utils/seo";
import { stationFirst } from "@/utils/announcements";
import MaintenanceNotice from "@/components/MaintenanceNotice";
import type { IMaintenance } from "@/services/maintenance";

interface RadioAppProps {
  stations: IStation[];
  selectedStation?: IStation | null;
  showReviews?: boolean;
  initialReviews?: InitialReviews;
  /** Build-time announcements snapshot (every station's), rendered into the HTML. */
  announcements?: IAnnouncementsSnapshot;
  /** Build-time stories for the bar above the announcements. */
  stories?: StoryBubble[];
  /** Set when the API was in maintenance at build time (the page renders in maintenance mode). */
  maintenance?: IMaintenance | null;
}

interface RadioContentProps {
  showReviews: boolean;
  initialStationId?: number;
  initialReviews?: InitialReviews;
}

function RadioContent({ showReviews, initialStationId, initialReviews }: RadioContentProps) {
  const { ctx } = useContext(Context);

  useUpdateContextMetadata();
  useFavouriteStations();

  useEffect(() => {
    initPostHog();
  }, []);

  // Update document title when station changes; restore the page's own
  // title when the station is deselected (back navigation to homepage)
  const pageTitleRef = useRef<string | null>(null);
  useEffect(() => {
    if (pageTitleRef.current === null) pageTitleRef.current = document.title;
    if (ctx.selectedStation) {
      document.title = stationTitle(ctx.selectedStation.title);
    } else {
      document.title = pageTitleRef.current;
    }
  }, [ctx.selectedStation?.title]);

  useEffect(() => {
    setAppPlace(ctx.selectedStation?.slug ?? "");
  }, [ctx.selectedStation?.slug]);

  return (
    <NoInternetConnection>
      {ctx.selectedStation ? <Header /> : <HeaderHomepage />}
      {/* Under the station, above its announcements and the stations. */}
      {ctx.selectedStation && <SharedSong />}
      <Stations />
      <DownloadAppBanner />
      {/* Reviews come from the API: none while it is in maintenance */}
      {showReviews && ctx.selectedStation && !ctx.maintenance && (
        <StationReviewsSection
          stationId={ctx.selectedStation.id}
          stationTitle={ctx.selectedStation.title}
          stationSlug={ctx.selectedStation.slug}
          initialReviews={
            // Build-time reviews belong to the server-rendered station only;
            // after a client-side station switch the section refetches instead.
            ctx.selectedStation.id === initialStationId ? initialReviews : undefined
          }
        />
      )}
      <FooterLinks showStoreBadges={false} />
      {ctx.selectedStation ? <RadioPlayer /> : <MaintenanceNotice floating />}
      <ToastContainer />
    </NoInternetConnection>
  );
}

/**
 * The selected station's announcements lead the card. Picking a station, the player's previous /
 * next and Back change it without a page load, so the card follows it here.
 */
function SelectedStationAnnouncements({
  snapshot,
  children,
}: {
  snapshot?: IAnnouncementsSnapshot;
  children: React.ReactNode;
}) {
  const { ctx } = useContext(Context);
  const slug = ctx.selectedStation?.slug;
  const forStation = useMemo(() => snapshot && stationFirst(snapshot, slug), [snapshot, slug]);
  return <AnnouncementsProvider snapshot={forStation}>{children}</AnnouncementsProvider>;
}

export default function RadioApp({
  stations,
  selectedStation = null,
  showReviews = false,
  initialReviews,
  announcements,
  stories,
  maintenance = null,
}: RadioAppProps) {
  const initialState = {
    stations,
    selectedStation,
    favouriteStations: getPrepaintFavouriteStations(stations),
    maintenance,
  };

  return (
    <ContextProvider initialState={initialState}>
      <SelectedStationAnnouncements snapshot={announcements}>
        <StoriesProvider stories={stories}>
          <RadioContent
            showReviews={showReviews}
            initialStationId={selectedStation?.id}
            initialReviews={initialReviews}
          />
        </StoriesProvider>
      </SelectedStationAnnouncements>
    </ContextProvider>
  );
}
