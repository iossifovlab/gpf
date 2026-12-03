import {
  Component,
  AfterViewInit,
  Input,
  ViewChildren,
  ViewContainerRef,
  QueryList,
  ChangeDetectionStrategy
} from '@angular/core';
import { PedigreeCounter } from '../variant-reports';
import {
  CommonReportsPedigreeCellComponent
} from '../common-reports-pedigree-cell/common-reports-pedigree-cell.component';

@Component({
  // An attribute selector: the host is an SVG or a table element.
  // eslint-disable-next-line @angular-eslint/component-selector
  selector: '[gpf-common-reports-row]',
  templateUrl: './common-reports-row.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  standalone: false
})
export class CommonReportsRowComponent implements AfterViewInit {
  @Input() public pedigreeGroup: PedigreeCounter[];
  @Input() public modalSimpleView: boolean;
  @ViewChildren('gpfPedigreeHost', {read: ViewContainerRef}) public gpfPedigreeHost: QueryList<ViewContainerRef>;

  public ngAfterViewInit(): void {
    const hosts = this.gpfPedigreeHost.toArray();
    for (let i = 0; i < this.pedigreeGroup.length; i++) {
      setTimeout(() => {
        this.createPedigree(hosts[i], this.pedigreeGroup[i]);
      }, 1);
    }
  }

  private createPedigree(viewContainer: ViewContainerRef, pedigree: PedigreeCounter): void {
    const component = viewContainer.createComponent(CommonReportsPedigreeCellComponent);
    component.instance.pedigree = pedigree;
    component.setInput('modalSimpleView', this.modalSimpleView);
  }
}
