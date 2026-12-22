/// Formats elapsed seconds for display. Callers own missing values and freshness rules.
enum ElapsedAge {
    /// Use completed units only. Fixed 30-day months avoid calendar and time-zone
    /// differences. Longer intervals stay in months, including beyond a year.
    static func label(_ seconds: Int) -> String {
        let elapsed = max(0, seconds)
        let minute = 60
        let hour = 60 * minute
        let day = 24 * hour
        let week = 7 * day
        let month = 30 * day

        if elapsed >= month { return "\(elapsed / month)mo" }
        if elapsed >= week { return "\(elapsed / week)wk" }
        if elapsed >= day { return "\(elapsed / day)d" }
        if elapsed >= hour {
            let hours = elapsed / hour
            return hours == 1 ? "1hr" : "\(hours)hrs"
        }
        if elapsed >= minute { return "\(elapsed / minute)min" }
        return "\(elapsed)s"
    }
}
