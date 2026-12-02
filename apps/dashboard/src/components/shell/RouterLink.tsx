import { Link } from 'react-router-dom'
import type { LinkComponent } from '../ui'

// The design-system components take any link; the app gives them the router's, so navigation
// stays client-side. Relative addresses such as "?step=2" keep the current page.
export const RouterLink: LinkComponent = ({ href, ...rest }) => <Link to={href} {...rest} />
