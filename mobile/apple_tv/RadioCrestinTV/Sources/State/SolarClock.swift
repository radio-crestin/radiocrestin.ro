import Foundation

/// Whether it is dark outside, for the night background pictures.
///
/// The TV knows no location: Romania's time zone stands for Romania
/// (most listeners); elsewhere the time zone's standard offset gives the
/// longitude and Europe's middle the latitude. Good to a quarter of an
/// hour or so, which is enough to swap pictures after dusk.
enum SolarClock {
    struct Place: Equatable {
        let latitude: Double
        let longitude: Double
    }

    /// Dark: the sun more than 6° under the horizon, after civil dusk and
    /// before civil dawn, when the sky has gone deep blue or black.
    static func isDark(at date: Date, in place: Place) -> Bool {
        elevation(at: date, in: place) < -6
    }

    /// Where a TV in `timeZone` probably is.
    static func place(for timeZone: TimeZone) -> Place {
        if ["Europe/Bucharest", "Europe/Chisinau"].contains(timeZone.identifier) {
            return Place(latitude: 45.9, longitude: 24.9)
        }
        let now = Date()
        let standardOffset = Double(timeZone.secondsFromGMT(for: now))
            - timeZone.daylightSavingTimeOffset(for: now)
        return Place(latitude: 45, longitude: standardOffset / 3600 * 15)
    }

    /// The sun's height over the horizon, in degrees (NOAA's short
    /// formulas, within a fraction of a degree).
    static func elevation(at date: Date, in place: Place) -> Double {
        let days = date.timeIntervalSince1970 / 86_400 + 2_440_587.5 - 2_451_545
        let meanLongitude = 280.460 + 0.985_647_4 * days
        let meanAnomaly = radians(357.528 + 0.985_600_3 * days)
        let eclipticLongitude = radians(
            meanLongitude + 1.915 * sin(meanAnomaly)
                + 0.020 * sin(2 * meanAnomaly)
        )
        let obliquity = radians(23.439 - 0.000_000_4 * days)
        let declination = asin(sin(obliquity) * sin(eclipticLongitude))
        let rightAscension = atan2(
            cos(obliquity) * sin(eclipticLongitude), cos(eclipticLongitude)
        )
        let siderealDegrees = (280.460_618_37 + 360.985_647_366_29 * days)
            .truncatingRemainder(dividingBy: 360)
        let hourAngle = radians(siderealDegrees + place.longitude)
            - rightAscension
        let latitude = radians(place.latitude)
        let height = asin(
            sin(latitude) * sin(declination)
                + cos(latitude) * cos(declination) * cos(hourAngle)
        )
        return height * 180 / .pi
    }

    private static func radians(_ degrees: Double) -> Double {
        degrees * .pi / 180
    }
}
